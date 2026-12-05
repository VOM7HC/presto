"""Build step of the driver project: refresh, reconfigure if needed, build.

1. ``presto_setup.py build-check`` re-syncs the snapshot and re-runs the legacy
   generation steps whose inputs changed or whose outputs are missing.
2. CMake's own regeneration rule for the product project
   (``CMakeScripts/ReRunCMake.make``, what its ZERO_CHECK target runs) is run
   here, before xcodebuild loads that project, so a changed manifest,
   inventory or settings file regenerates the project and its new sources
   build in this same invocation. A configure input that no longer exists
   (for example a deleted libvpx header) also forces the reconfigure.
3. ``cmake --build`` builds the product project's ``OperaApp`` target (which
   depends on the other targets and assembles the bundle).
   Its complete xcodebuild log goes to ``presto_setup/logs/product-build.log``
   (the clang warnings of a full build fill hundreds of megabytes, which the
   driver's Xcode would have to buffer as script output); this step prints the
   task counts, the errors and the end of the log.

xcodebuild runs here from inside the driver's own Xcode build, whose script
environment carries the driver's build settings. The product build therefore
gets a clean environment: PATH and a few user variables as recorded at
configure time, plus PERL5LIB.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time


def log(msg):
    print("[product-build] " + msg, flush=True)


def clean_env(cfg):
    env = dict(cfg.get("env", {}))
    env["PERL5LIB"] = cfg.get("perl5lib", "")
    for k, v in os.environ.items():
        if k.startswith("PRESTO_"):
            env[k] = v
    return env


def configure_inputs(product_build):
    rerun = os.path.join(product_build, "CMakeScripts", "ReRunCMake.make")
    text = open(rerun, encoding="utf-8").read()
    files = []
    for m in re.finditer(r"^TARGETS \+= \$\(subst \$\(space\),\$\(spaceplus\),\$\(wildcard (.*)\)\)$", text, re.M):
        files.append(m.group(1))
    return rerun, files


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setup-args-file", required=True)
    ap.add_argument("--product-build", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("xcodebuild_args", nargs="*")
    args = ap.parse_args()
    cfg = json.load(open(args.config))
    setup = json.load(open(args.setup_args_file))
    env = clean_env(cfg)

    t0 = time.time()
    rc = subprocess.run([setup["python"], "-I", setup["script"], "build-check"] + setup["args"], env=env).returncode
    if rc != 0:
        return rc

    rerun, inputs = configure_inputs(args.product_build)
    check_cache = os.path.join(args.product_build, "CMakeFiles", "cmake.check_cache")
    missing = [f for f in inputs if not os.path.exists(f)]
    if missing:
        log("configure input missing (%s); reconfiguring the product project" % missing[0])
        if os.path.exists(check_cache):
            os.remove(check_cache)
    rc = subprocess.run(["make", "-s", "-f", rerun], cwd=args.product_build, env=env).returncode
    if rc != 0:
        log("reconfiguring the product project failed (%d)" % rc)
        return rc

    cmd = [cfg["cmake"], "--build", args.product_build, "--config", "Release", "--target", "OperaApp"]
    extra = os.environ.get("PRESTO_XCODEBUILD_ARGS", "").split()
    if extra:
        cmd += ["--"] + extra
    logfile = os.path.join(os.path.dirname(args.setup_args_file), "logs", "product-build.log")
    log(" ".join(cmd) + "  > " + logfile)
    with open(logfile, "w") as f:
        rc = subprocess.run(cmd, env=env, stdout=f, stderr=subprocess.STDOUT).returncode
    counts, errors, tail = {}, [], []
    with open(logfile, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.match(r"^([A-Z][A-Za-z+]+) \S", line)
            if m and "(in target '" in line:
                counts[m.group(1)] = counts.get(m.group(1), 0) + 1
            if " error: " in line or line.startswith(("error:", "ld: ", "** BUILD")) or "[presto-" in line \
                    or line.startswith("[stage]"):
                errors.append(line.rstrip())
            tail.append(line.rstrip())
            tail = tail[-40:]
    log("tasks: " + ", ".join("%s %d" % kv for kv in sorted(counts.items())))
    for line in errors[-60:]:
        print(line)
    if rc != 0:
        print("\n".join(tail))
    log("product build finished with %d (%.1fs)" % (rc, time.time() - t0))
    return rc


if __name__ == "__main__":
    sys.exit(main())
