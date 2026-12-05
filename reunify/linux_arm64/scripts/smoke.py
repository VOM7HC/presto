"""Loopback JavaScript and layout smoke test for the packaged Linux products.

  smoke.py --work DIR --output result.json --product legacy=A.deb --product cmake=B.deb

Each package is extracted with dpkg-deb into DIR/<label>/root and launched as
an isolated install: bubblewrap lays the payload's usr/ over the host /usr
in a private mount namespace (a merged tree bound read-only), with a private network
namespace (loopback only, with host names resolved from /etc/hosts only, see
private_nsswitch), a private PID namespace, a private /tmp, its own Xvfb
display and a fresh profile selected with OPERA_PERSONALDIR. Nothing is
installed on the host.

Inside the sandbox scripts/smoke_runner.py serves the test page on
127.0.0.1, starts the packaged /usr/bin/opera-next wrapper with the page URL,
waits for the page's proof request and records the window titles. The page
passes when Presto's window.opera is present, a CSS-sized fixture measures
123x20 pixels, two 50-pixel floats with a 10-pixel margin sit side by side
(offsetLeft 0 and 60, equal offsetTop), a table cell lays out to 77 pixels and
a script computation (JSON round trip and sort) gives the expected value. The
script then sets the window title and requests the proof URL with the
measurements.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def merge_host_usr(payload_usr, host_mount):
    """Complete the extracted payload's usr/ into a whole /usr: every host
    /usr entry the payload lacks becomes a symbolic link into host_mount,
    where the sandbox binds the host /usr; a directory present in both is
    merged recursively. The sandbox then binds this tree on /usr. This needs
    two mounts and no --overlay-src (bubblewrap 0.10+), so it works with the
    bubblewrap 0.9 of Ubuntu 24.04."""
    def merge(rel):
        host_dir = os.path.join("/usr", rel)
        pay_dir = os.path.join(payload_usr, rel)
        pay = set(os.listdir(pay_dir))
        for name in sorted(os.listdir(host_dir)):
            h, p = os.path.join(host_dir, name), os.path.join(pay_dir, name)
            if name not in pay:
                os.symlink(os.path.join(host_mount, rel, name), p)
            elif (os.path.isdir(p) and not os.path.islink(p)
                  and os.path.isdir(h) and not os.path.islink(h)):
                merge(os.path.join(rel, name))

    merge("")


def private_nsswitch(path):
    """Write the host's nsswitch.conf with 'hosts: files' for the sandbox.

    The private network namespace has only loopback, but the host file system
    is bound, and with nss-resolve (Debian's 'hosts: ... resolve ...') glibc
    asks systemd-resolved over its Unix socket, outside the namespace: the
    browser would resolve its start-up hosts and get synchronous ENETUNREACH
    from connect(). With 'hosts: files' names resolve from /etc/hosts only, as
    on a host whose resolver (127.0.0.53) is unreachable from the namespace.
    Returns False when the host has no nsswitch.conf to replace."""
    try:
        lines = open("/etc/nsswitch.conf").read().splitlines()
    except FileNotFoundError:
        return False
    lines = [l for l in lines if not re.match(r"\s*hosts\s*:", l)] + ["hosts: files"]
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")
    return True


def run_product(label, deb, work, timeout):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", label):
        raise SystemExit("product label must be a single directory name: %r" % label)
    work = os.path.realpath(work)
    test = os.path.join(work, label)
    if os.path.islink(test):
        raise SystemExit("refusing to use symbolic link %s" % test)
    if os.path.exists(test):
        shutil.rmtree(test)
    root = os.path.join(test, "root")
    profile = os.path.join(test, "profile")
    home = os.path.join(test, "home")
    host_usr = os.path.join(test, "host-usr")
    for d in (root, profile, home, host_usr):
        os.makedirs(d)
    subprocess.run(["dpkg-deb", "-x", os.path.abspath(deb), root], check=True)
    merge_host_usr(os.path.join(root, "usr"), host_usr)
    result_path = os.path.join(test, "runner.json")
    nsswitch = os.path.join(test, "nsswitch.conf")
    argv = ["bwrap", "--die-with-parent", "--unshare-net", "--unshare-pid", "--unshare-ipc",
            "--dev-bind", "/", "/",
            "--ro-bind", "/usr", host_usr,
            "--ro-bind", os.path.join(root, "usr"), "/usr",
            *(["--ro-bind", nsswitch, "/etc/nsswitch.conf"] if private_nsswitch(nsswitch) else []),
            "--tmpfs", "/tmp",
            "--clearenv",
            "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "HOME", home,
            "--setenv", "LANG", "C.UTF-8",
            "--setenv", "OPERA_PERSONALDIR", profile,
            "--chdir", test,
            "--", sys.executable, "-I", os.path.join(HERE, "smoke_runner.py"),
            "--profile", profile, "--output", result_path, "--timeout", str(timeout),
            "--screenshot", os.path.join(test, "screen.xwd")]
    with open(os.path.join(test, "sandbox.log"), "w") as log:
        log.write(" ".join(argv) + "\n")
        log.flush()
        rc = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT, timeout=timeout + 120).returncode
    try:
        evidence = json.load(open(result_path))
    except (OSError, ValueError):
        evidence = {"passed": False, "error": "runner produced no result"}
    evidence.update({"product": label, "deb": os.path.abspath(deb), "root": root, "sandbox_exit": rc,
                     "sandbox_command": argv})
    evidence["passed"] = bool(evidence.get("passed")) and rc == 0
    return evidence


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--work", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--product", action="append", required=True, help="label=package.deb")
    p.add_argument("--timeout", type=float, default=90)
    args = p.parse_args()
    os.makedirs(args.work, exist_ok=True)
    results = []
    for spec in args.product:
        label, path = spec.split("=", 1)
        results.append(run_product(label, path, args.work, args.timeout))
    with open(args.output, "w") as f:
        json.dump(results, f, indent=2)
        f.write("\n")
    for r in results:
        print("%-8s %s  proof=%s title=%s measurements=%s exit=%s" % (
            r["product"], "PASS" if r["passed"] else "FAIL", r.get("page_and_script"), r.get("title_pass"),
            r.get("measurements"), r.get("exit")))
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
