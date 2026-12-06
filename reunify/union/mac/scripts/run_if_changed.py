"""Run a legacy script-phase command list only when one of its inputs changed.

  run_if_changed.py --stamp STAMP [--input FILE]... [--input-env VAR]... --cwd DIR -- CMD... [:: CMD...]...

The legacy targets run stripsymbols.pl (OperaFramework) and the version.plist,
strip_file.py and buildresources.pl commands (OperaApp) as shell-script phases:
after the link and before Xcode's deployment-postprocessing Strip, on every
build. The port runs them in the same place, as CMake POST_BUILD commands of the
same targets, but only when STAMP is missing or older than an input; afterwards
STAMP is touched. ``--input-env`` names an input by an Xcode build setting from
the script environment, e.g. LD_DEPENDENCY_INFO_FILE, which the linker rewrites
on every link of the target. Commands are separated by ``::``.
"""

import argparse
import os
import subprocess
import sys


def main():
    argv = sys.argv[1:]
    if "--" not in argv:
        raise SystemExit("run_if_changed.py: missing -- before the commands")
    i = argv.index("--")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stamp", required=True)
    ap.add_argument("--input", action="append", default=[])
    ap.add_argument("--input-env", action="append", default=[])
    ap.add_argument("--cwd", required=True)
    ap.add_argument("--name", default="step")
    args = ap.parse_args(argv[:i])
    commands, cur = [], []
    for w in argv[i + 1:]:
        if w == "::":
            commands.append(cur)
            cur = []
        else:
            cur.append(w)
    if cur:
        commands.append(cur)
    inputs = list(args.input)
    for var in args.input_env:
        value = os.environ.get(var)
        if not value:
            raise SystemExit("run_if_changed.py: %s is not set in the environment" % var)
        # Script phases run with CURRENT_ARCH=undefined_arch; the linker wrote
        # the file for the target's single architecture.
        archs = os.environ.get("ARCHS", "").split()
        if "/undefined_arch/" in value and len(archs) == 1:
            value = value.replace("/undefined_arch/", "/%s/" % archs[0])
        inputs.append(value)
    try:
        stamp = os.stat(args.stamp).st_mtime_ns
    except OSError:
        stamp = None
    reason = None if stamp is not None else "no stamp"
    for f in inputs:
        try:
            m = os.stat(f).st_mtime_ns
        except OSError:
            raise SystemExit("run_if_changed.py: input %s does not exist" % f)
        if reason is None and m > stamp:
            reason = "newer input " + f
    if reason is None:
        print("[%s] up to date" % args.name, flush=True)
        return 0
    print("[%s] running (%s)" % (args.name, reason), flush=True)
    for cmd in commands:
        rc = subprocess.run(cmd, cwd=args.cwd).returncode
        if rc != 0:
            print("[%s] %s failed with %d" % (args.name, cmd[0], rc), flush=True)
            return rc
    with open(args.stamp, "a"):
        pass
    os.utime(args.stamp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
