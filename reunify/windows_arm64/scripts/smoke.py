"""Loopback HTML, JavaScript and layout smoke test for staged Windows builds.

Each product is copied to its own directory and started with its own fresh
profile (-pd), hardware acceleration disabled and the test page in a new tab
(-newtab; -nowin suppresses the command-line URL). The page passes when Presto
is present and a CSS-sized element measures 123 pixels: its script then sets
the window title and requests a proof URL from the loopback server. These are
the settings of the legacy Windows smoke test, run here on ARM64.

  python smoke.py --work DIR --output result.json --product legacy=PATH --product cmake=PATH
"""

import argparse
import ctypes
import ctypes.wintypes as wt
import http.server
import json
import re
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

VERSION = "12.15.60000"
SETTLE_SECONDS = 3      # after the proof, before the first close request
CLOSE_RETRY = 5         # seconds between close requests
CLOSE_TIMEOUT = 30      # seconds the browser has to exit cleanly
PAGE = """<!doctype html>
<html><head><title>Presto smoke pending</title>
<style>#fixture { width: 123px; height: 20px; }</style></head>
<body><div id="fixture">Presto smoke</div>
<script>
  if (window.opera && document.getElementById('fixture').offsetWidth === 123) {
    document.title = 'Presto smoke PASS';
    window.smokeProbe = new Image();
    window.smokeProbe.src = 'paint-and-script-ok';
  }
</script></body></html>"""

callback_type = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.EnumWindows.argtypes = [callback_type, wt.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]


def windows(pid):
    found = []

    @callback_type
    def visit(hwnd, _):
        owner = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, len(title))
            found.append((hwnd, title.value))
        return True

    user32.EnumWindows(visit, 0)
    return found


def run(label, source, work, timeout):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", label) or label.endswith("."):
        raise SystemExit("product label must be a single directory name: %r" % label)
    test = work / label
    for p in (work, test):
        if p.is_symlink() or p.is_junction():
            raise SystemExit("refusing to remove %s: %s is a junction or symbolic link" % (test, p))
    if test.exists():
        shutil.rmtree(test)
    target = test / "release"
    profile = test / "profile"
    shutil.copytree(source, target)
    profile.mkdir(parents=True)
    (profile / "operaprefs.ini").write_text(
        "Opera Preferences version 2.1\n\n"
        "[Install]\nNewest Used Version=%s\nFirst Used Version=%s\n\n"
        "[User Prefs]\nPreferences Version=6\nEnable Usage Statistics=0\n" % (VERSION, VERSION),
        encoding="utf-8")
    route = "/" + secrets.token_hex(16) + "/"
    evidence = {"product": label, "source": str(source), "copy": str(target), "profile": str(profile),
                "requests": []}
    proof = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            evidence["requests"].append({"path": path, "user_agent": self.headers.get("User-Agent", "")})
            if path == route:
                payload = PAGE.encode("ascii")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=us-ascii")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            elif path == route + "paint-and-script-ok":
                self.send_response(204)
                self.end_headers()
                proof.set()
            else:
                self.send_error(404)

        def log_message(self, *args):
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        url = "http://127.0.0.1:%d%s" % (server.server_port, route)
        argv = [str(target / "opera.exe"), "-pd", str(profile), "-nohwaccel", "-newtab", url]
        evidence["command"] = argv
        started = time.monotonic()
        process = subprocess.Popen(argv, cwd=target, startupinfo=startup)
        try:
            deadline = started + timeout
            while process.poll() is None and time.monotonic() < deadline:
                if proof.wait(0.25):
                    break
            evidence["page_and_script"] = proof.is_set()
            evidence["seconds_to_proof"] = round(time.monotonic() - started, 1) if proof.is_set() else None
            evidence["running_at_probe"] = process.poll() is None
            evidence["window_titles"] = [t for _, t in windows(process.pid) if t]
            evidence["title_pass"] = any(t.startswith("Presto smoke PASS") for t in evidence["window_titles"])
            evidence["profile_files_written"] = sum(p.is_file() for p in profile.rglob("*"))
        finally:
            if process.poll() is None:
                # The proof arrives about a second after launch, while a fresh
                # profile is still being written; let that settle, then ask the
                # browser to close (again every few seconds if it is still
                # starting up). A clean exit is still required: a browser that
                # does not exit in time is killed and the run fails.
                time.sleep(SETTLE_SECONDS)
                close_started = time.monotonic()
                requests = 0
                while process.poll() is None and time.monotonic() - close_started < CLOSE_TIMEOUT:
                    for hwnd, title in windows(process.pid):
                        if "Opera" in title or "Presto smoke" in title:
                            user32.PostMessageW(hwnd, 0x0010, 0, 0)   # WM_CLOSE
                    requests += 1
                    try:
                        process.wait(timeout=CLOSE_RETRY)
                    except subprocess.TimeoutExpired:
                        pass
                evidence["close_requests"] = requests
                evidence["seconds_to_exit"] = round(time.monotonic() - close_started, 1)
                if process.poll() is None:
                    evidence["forced_test_process_exit"] = True
                    process.terminate()
                    process.wait(timeout=5)
            evidence["exit_code"] = process.returncode
            server.shutdown()
            thread.join()
    evidence["passed"] = bool(evidence["page_and_script"] and evidence["running_at_probe"]
                              and evidence["title_pass"] and evidence["exit_code"] == 0
                              and not evidence.get("forced_test_process_exit"))
    return evidence


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--work", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--product", action="append", required=True, help="label=staged directory")
    p.add_argument("--timeout", type=float, default=60)
    args = p.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    results = []
    for spec in args.product:
        label, path = spec.split("=", 1)
        results.append(run(label, Path(path), args.work, args.timeout))
    args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for r in results:
        print("%-8s %s  proof=%s title=%s exit=%s" % (r["product"], "PASS" if r["passed"] else "FAIL",
              r["page_and_script"], r["title_pass"], r["exit_code"]))
    if not all(r["passed"] for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
