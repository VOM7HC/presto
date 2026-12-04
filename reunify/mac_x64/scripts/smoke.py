"""Launch Opera.app from each DMG's payload and prove JavaScript and layout.

For each ``--product LABEL=DMG`` (run one after the other):

1. mount the DMG read-only (hdiutil attach -readonly -nobrowse);
2. create a fresh personal directory (the launcher's ``-pd`` option) holding
   the first-run state (accepted license, current version, no usage reports,
   no default-browser or startup dialog);
3. serve one page on 127.0.0.1 under a random path; the page measures a fixed
   box, two floats and a table cell, runs a JSON round trip and an array sort,
   checks ``window.opera`` and requests ``pass?...`` or ``fail?...`` with the
   measurements;
4. start ``<mount>/Opera.app/Contents/MacOS/Opera -pd <profile> -nosession
   -nomail`` in its own process group, then hand it the URL the way macOS does,
   ``open -a <mount>/Opera.app <url>`` (an open-URL Apple Event to that running
   instance; repeated every 5 s until the page is requested). The Mac launcher
   does not open URL arguments given on its command line;
5. wait for the proof request, check with lsof that its TCP connection belongs
   to the process started in step 4 (the instance using that profile), stop
   the browser and detach the image.

The run passes when every product requested ``pass`` with the expected
measurements and a Presto user agent.

Mount points and profiles live in a fresh directory under $TMPDIR: macOS
privacy consent (TCC) blocks an unsigned app that opens files below ~/Desktop,
~/Documents or ~/Downloads until someone answers a prompt. The browser logs and
the profile file lists are copied to the evidence directory (--work).
"""

import argparse
import http.server
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit

# The first-run state ResourceUtils::DetermineFirstRunType reads as a normal
# run: the current version (12.15, build 40000) and an empty beta name. Without
# "Newest Used Beta Name" every start is an upgrade run, which opens the
# upgrade page instead of the command-line URL.
VERSION = "12.15.40000"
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


def owners(port):
    """PIDs owning the local end 127.0.0.1:<port> of a TCP connection."""
    out = subprocess.run(["lsof", "-nP", "-Fp", "-iTCP@127.0.0.1:%d" % port], capture_output=True, text=True).stdout
    return sorted({int(l[1:]) for l in out.splitlines() if l.startswith("p")} - {os.getpid()})


def run_one(label, dmg, work, scratch, timeout):
    res = {"label": label, "dmg": os.path.abspath(dmg), "requests": []}
    mnt = os.path.join(scratch, label + "-mount")
    profile = os.path.join(scratch, label + "-profile")
    for p in (mnt, profile):
        if os.path.lexists(p):
            shutil.rmtree(p)
    os.makedirs(mnt)
    os.makedirs(profile)
    with open(os.path.join(profile, "operaprefs.ini"), "w") as f:
        f.write("Opera Preferences version 2.1\n\n"
                "[State]\nAccept License=1\n\n"
                "[Install]\nNewest Used Version=%s\nNewest Used Beta Name=\nFirst Used Version=%s\n\n"
                "[User Prefs]\nPreferences Version=6\nEnable Usage Statistics=0\n"
                "Show Default Browser Dialog=0\nShow Startup Dialog=0\n" % (VERSION, VERSION))
    subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen", "-mountpoint", mnt, dmg],
                   check=True, capture_output=True)
    route = "/" + secrets.token_hex(16) + "/"
    proof = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parts = urlsplit(self.path)
            res["requests"].append({"path": parts.path.replace(route, "/<route>/"),
                                    "user_agent": self.headers.get("User-Agent", "")})
            if parts.path == route:
                payload = PAGE.encode("ascii")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=us-ascii")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            elif parts.path in (route + "pass", route + "fail"):
                q = {k: v[0] for k, v in parse_qs(parts.query).items()}
                res["measurements"] = {k: (int(v) if v.lstrip("-").isdigit() else v) for k, v in q.items()}
                res["page_verdict"] = parts.path.rsplit("/", 1)[1]
                res["user_agent"] = self.headers.get("User-Agent", "")
                res["client_port"] = self.client_address[1]
                res["client_pids"] = owners(self.client_address[1])
                self.send_response(204)
                self.end_headers()
                proof.set()
            else:
                self.send_error(404)

        def log_message(self, *a):
            pass

    proc = None
    try:
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = "http://127.0.0.1:%d%s" % (server.server_port, route)
            exe = os.path.join(mnt, "Opera.app", "Contents", "MacOS", "Opera")
            argv = [exe, "-pd", profile, "-nosession", "-nomail"]
            open_cmd = ["open", "-a", os.path.join(mnt, "Opera.app"), url]
            res["command"] = argv
            res["open_command"] = [a.replace(route, "/<route>/") for a in open_cmd]
            res["executable_realpath"] = os.path.realpath(exe)
            log = open(os.path.join(work, label + "-opera.log"), "w")
            t0 = time.monotonic()
            proc = subprocess.Popen(argv, cwd=scratch, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            res["open_attempts"] = 0
            next_open = t0 + 8
            while not proof.wait(0.5):
                if proc.poll() is not None or time.monotonic() - t0 > timeout:
                    break
                if time.monotonic() >= next_open and not res["requests"]:
                    subprocess.run(open_cmd, capture_output=True)
                    res["open_attempts"] += 1
                    next_open = time.monotonic() + 5
            res["seconds_to_proof"] = round(time.monotonic() - t0, 1) if proof.is_set() else None
            res["exit_before_proof"] = proc.poll()
            time.sleep(1)
            res["alive_after_proof"] = proc.poll() is None
            server.shutdown()
    finally:
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(10)
            except (subprocess.TimeoutExpired, ProcessLookupError):
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait(10)
        for _ in range(5):
            if subprocess.run(["hdiutil", "detach", mnt], capture_output=True).returncode == 0:
                break
            time.sleep(2)
        else:
            subprocess.run(["hdiutil", "detach", "-force", mnt], capture_output=True)
    res["profile_dir"] = profile
    res["profile_files"] = sorted(os.path.relpath(os.path.join(r, n), profile)
                                  for r, _, ns in os.walk(profile) for n in ns)[:200]
    res["browser_pid"] = proc.pid if proc else None
    res["proof_from_browser_pid"] = bool(proc) and res.get("client_pids") == [proc.pid]
    for f in ("operaprefs.ini", "global_history.dat"):
        if os.path.exists(os.path.join(profile, f)):
            shutil.copy(os.path.join(profile, f), os.path.join(work, "%s-%s" % (label, f)))
    m = res.get("measurements", {})
    res["pass"] = (res.get("page_verdict") == "pass" and all(m.get(k) == v for k, v in EXPECTED.items())
                   and "Presto" in res.get("user_agent", "") and res["proof_from_browser_pid"])
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--product", action="append", required=True, metavar="LABEL=DMG")
    ap.add_argument("--work", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--timeout", type=float, default=120)
    args = ap.parse_args()
    os.makedirs(args.work, exist_ok=True)
    scratch = tempfile.mkdtemp(prefix="presto-smoke-", dir=os.environ.get("TMPDIR") or None)
    results = []
    for spec in args.product:
        label, dmg = spec.split("=", 1)
        r = run_one(label, os.path.abspath(dmg), os.path.abspath(args.work), scratch, args.timeout)
        results.append(r)
        print("%s: %s (%s s, measurements %s, UA %s)" % (label, "PASS" if r["pass"] else "FAIL",
              r.get("seconds_to_proof"), r.get("measurements"), r.get("user_agent")))
    same = len({json.dumps(r.get("measurements"), sort_keys=True) for r in results}) == 1
    out = {"expected": EXPECTED, "results": results, "same_measurements": same,
           "pass": all(r["pass"] for r in results) and same}
    json.dump(out, open(args.output, "w"), indent=1)
    print("verdict: %s" % ("PASS" if out["pass"] else "FAIL"))
    return 0 if out["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
