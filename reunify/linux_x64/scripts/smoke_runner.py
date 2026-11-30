"""Runs inside the smoke-test sandbox (see smoke.py): serve the page on
127.0.0.1, start Xvfb and the packaged opera-next wrapper, wait for the proof
request, record window titles and stop the browser."""

import argparse
import http.server
import json
import os
import secrets
import shutil
import signal
import subprocess
import threading
import time
from urllib.parse import parse_qs, urlsplit

VERSION = "12.15.9999"
EXPECTED = {"w": 123, "h": 20, "f1": 0, "f2": 60, "ft": 1, "td": 77, "js": "1,2,3,10|presto"}
PAGE = """<!doctype html>
<html><head><title>Presto smoke pending</title>
<style>
  body { margin: 0; font: 12px sans-serif; }
  #fixture { width: 123px; height: 20px; }
  #floats { width: 300px; }
  #floats div { float: left; width: 50px; height: 10px; margin-right: 10px; }
  table { border-collapse: collapse; } td { width: 77px; padding: 0; border: 0; }
</style></head>
<body><div id="fixture">Presto smoke</div>
<div id="floats"><div id="f1"></div><div id="f2"></div></div>
<table><tr><td id="cell">x</td></tr></table>
<script>
  var $ = function (id) { return document.getElementById(id); };
  var m = { w: $('fixture').offsetWidth, h: $('fixture').offsetHeight,
            f1: $('f1').offsetLeft, f2: $('f2').offsetLeft,
            ft: $('f1').offsetTop === $('f2').offsetTop ? 1 : 0,
            td: $('cell').offsetWidth,
            js: JSON.parse(JSON.stringify([3, 10, 1, 2])).sort(function (a, b) { return a - b; }).join(',')
                + '|' + (window.opera ? 'presto' : 'none') };
  var ok = window.opera && m.w === 123 && m.h === 20 && m.f1 === 0 && m.f2 === 60 && m.ft === 1
           && m.td === 77 && m.js === '1,2,3,10|presto';
  document.title = ok ? 'Presto smoke PASS' : 'Presto smoke FAIL';
  var q = [];
  for (var k in m) q.push(k + '=' + encodeURIComponent(m[k]));
  window.smokeProbe = new Image();
  window.smokeProbe.src = (ok ? 'pass' : 'fail') + '?' + q.join('&');
</script></body></html>"""


def window_titles(env):
    out = subprocess.run(["xwininfo", "-root", "-tree"], env=env, capture_output=True, text=True).stdout
    titles = []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("0x") and '"' in line:
            t = line.split('"')[1]
            if t:
                titles.append(t)
    return titles


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--timeout", type=float, default=90)
    ap.add_argument("--screenshot")
    args = ap.parse_args()

    # First-run state: accepted license, no usage statistics, current version.
    with open(os.path.join(args.profile, "operaprefs.ini"), "w") as f:
        f.write("Opera Preferences version 2.1\n\n"
                "[State]\nAccept License=1\n\n"
                "[Install]\nNewest Used Version=%s\nFirst Used Version=%s\n\n"
                "[User Prefs]\nPreferences Version=6\nEnable Usage Statistics=0\n" % (VERSION, VERSION))

    route = "/" + secrets.token_hex(16) + "/"
    evidence = {"wrapper": "/usr/bin/opera-next", "requests": [], "profile": args.profile,
                "wrapper_text": open("/usr/bin/opera-next").read()}
    proof = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parts = urlsplit(self.path)
            evidence["requests"].append({"path": parts.path, "user_agent": self.headers.get("User-Agent", "")})
            if parts.path == route:
                payload = PAGE.encode("ascii")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=us-ascii")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            elif parts.path in (route + "pass", route + "fail"):
                q = {k: v[0] for k, v in parse_qs(parts.query).items()}
                evidence["measurements"] = {k: (int(v) if v.lstrip("-").isdigit() else v) for k, v in q.items()}
                evidence["page_verdict"] = parts.path.rsplit("/", 1)[1]
                self.send_response(204)
                self.end_headers()
                proof.set()
            else:
                self.send_error(404)

        def log_message(self, *a):
            pass

    display = ":%d" % (90 + os.getpid() % 9)
    xvfb = subprocess.Popen(["Xvfb", display, "-screen", "0", "1280x1024x24", "-nolisten", "tcp"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    env = dict(os.environ, DISPLAY=display)
    for _ in range(100):
        if subprocess.run(["xwininfo", "-root"], env=env, capture_output=True).returncode == 0:
            break
        time.sleep(0.1)
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = "http://127.0.0.1:%d%s" % (server.server_port, route)
        argv = ["/usr/bin/opera-next", "-nosession", "-nomail", url]
        evidence["command"] = argv
        log = open(os.path.join(os.path.dirname(args.output), "opera.log"), "w")
        started = time.monotonic()
        proc = subprocess.Popen(argv, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            deadline = started + args.timeout
            while proc.poll() is None and time.monotonic() < deadline:
                if proof.wait(0.25):
                    break
            time.sleep(1.0)  # let the title update reach the window manager hints
            evidence["page_and_script"] = proof.is_set()
            evidence["seconds_to_proof"] = round(time.monotonic() - started, 1) if proof.is_set() else None
            evidence["running_at_probe"] = proc.poll() is None
            evidence["window_titles"] = window_titles(env)
            evidence["title_pass"] = any("Presto smoke PASS" in t for t in evidence["window_titles"])
            if args.screenshot and shutil.which("xwd"):
                with open(args.screenshot, "wb") as shot:
                    subprocess.run(["xwd", "-root", "-silent"], env=env, stdout=shot, stderr=subprocess.DEVNULL)
            evidence["profile_files_written"] = sum(len(f) for _, _, f in os.walk(args.profile))
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    evidence["forced_kill"] = True
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
            evidence["exit"] = proc.returncode
            server.shutdown()
            thread.join()
            xvfb.terminate()
            xvfb.wait()
    m = evidence.get("measurements", {})
    evidence["expected"] = EXPECTED
    evidence["measurements_pass"] = all(m.get(k) == v for k, v in EXPECTED.items())
    evidence["passed"] = bool(evidence["page_and_script"] and evidence.get("page_verdict") == "pass"
                              and evidence["measurements_pass"] and evidence["running_at_probe"]
                              and evidence["title_pass"] and not evidence.get("forced_kill"))
    with open(args.output, "w") as f:
        json.dump(evidence, f, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
