"""Run the unchanged Paxage packager for the `stage` target.

  stage.py --snapshot S --buildroot B --packages P --stage T --depfile D -- <package args>

Runs ``platforms/paxage/package <package args> --clean never`` from the
snapshot root. Paxage stages the Debian payload under ``P/temp/<product>.deb/<stem>/``
and builds the package from it. After a successful run this script moves that
staging tree to ``T`` (replacing the previous one), removes ``P/temp`` and
rewrites Paxage's dependency record (``P/timestamp.d``, paths relative to the
snapshot) as an absolute-path Ninja depfile ``D``.
"""

import argparse
import glob
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from clean import clean


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--buildroot", required=True)
    ap.add_argument("--packages", required=True)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--depfile", required=True)
    ap.add_argument("package_args", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    pkg_args = args.package_args[1:] if args.package_args[:1] == ["--"] else args.package_args
    snapshot = os.path.abspath(args.snapshot)
    packages = os.path.abspath(args.packages)
    stage = os.path.abspath(args.stage)
    timestamp = pkg_args[pkg_args.index("--timestamp") + 1]

    # Paxage removes and recreates P/temp itself; start without stale output.
    clean(Path(snapshot).parent, ["packages/temp"])
    for name in ("packages.list",):
        p = os.path.join(packages, name)
        if os.path.exists(p):
            os.remove(p)
    os.makedirs(packages, exist_ok=True)
    cmd = [os.path.join(snapshot, "platforms/paxage/package")] + pkg_args[:-1] + ["--clean", "never", pkg_args[-1]]
    print("cd %s && %s" % (snapshot, " ".join(cmd)), flush=True)
    rc = subprocess.run(cmd, cwd=snapshot).returncode
    if rc != 0:
        print("stage.py: Paxage failed with exit code %d" % rc, file=sys.stderr)
        return rc

    listed = []
    with open(os.path.join(packages, "packages.list")) as f:
        listed = [line.strip() for line in f if line.strip()]
    debs = [p for p in listed if p.endswith(".deb")]
    if len(debs) != 1 or not os.path.isfile(os.path.join(packages, debs[0])):
        print("stage.py: expected one .deb in %s, got %s" % (packages, listed), file=sys.stderr)
        return 1

    # PackageConfig: temp/<product>.<type>/<stem>/ holds DEBIAN/ and usr/.
    temp = os.path.join(packages, "temp")
    stem = debs[0][:-len(".deb")]
    staged = glob.glob(os.path.join(temp, "*.deb", stem))
    if len(staged) != 1 or not os.path.isdir(os.path.join(staged[0], "DEBIAN")):
        print("stage.py: expected one staged Debian tree %s/*.deb/%s, got %s" % (temp, stem, staged), file=sys.stderr)
        return 1
    if os.path.lexists(stage):
        clean(Path(snapshot).parent, ["stage"])
    os.makedirs(os.path.dirname(stage), exist_ok=True)
    os.rename(staged[0], stage)
    clean(Path(snapshot).parent, ["packages/temp"])

    # Ninja depfile from Paxage's dependency record.
    with open(timestamp + ".d") as f:
        text = f.read().replace("\\\n", " ")
    target, deps = text.split(":", 1)
    out = []
    for d in deps.split():
        p = os.path.normpath(os.path.join(snapshot, d))
        if os.path.isfile(p):  # directories are walked by Paxage, not inputs
            out.append(p.replace(" ", "\\ "))
    os.makedirs(os.path.dirname(os.path.abspath(args.depfile)), exist_ok=True)
    with open(args.depfile + ".tmp", "w") as f:
        f.write("%s: \\\n  %s\n" % (os.path.abspath(timestamp), " \\\n  ".join(out)))
    os.replace(args.depfile + ".tmp", args.depfile)
    # The depfile is newer than the timestamp Paxage wrote; keep the stamp last.
    os.utime(timestamp)
    print("stage.py: %s -> %s, staged %s" % (debs[0], packages, stage))
    return 0


if __name__ == "__main__":
    sys.exit(main())
