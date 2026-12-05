"""Configure libvpx and record its build commands for CMake.

Flower's libvpx flow runs the bundled ``build/opera/unix/Makefile``, whose
recipe runs libvpx's ``configure`` with the Opera options and then libvpx's
own make. On AArch64 Linux the Makefile selects ``--target=generic-gnu``, the
portable C build: there are no assembly sources. This script runs that same
Makefile with ``make -n V=1``: the recipe still executes ``configure`` (it
contains ``$(MAKE)``) and libvpx's make still creates its generated headers
while remaking its dependency files, but it only prints the compile, archive
and strip commands. CMake then owns those steps. Any assembler command in the
dry run (a non-generic target) is an error, since this port has no rule for it.

The configuration runs in a scratch directory. Its files are copied into the
libvpx build directory only when their contents changed, so a reconfigure that
changes nothing does not touch ``vpx_config.h`` and friends.
"""

import argparse
import filecmp
import json
import os
import shlex
import shutil
import subprocess
import sys


def log(msg):
    print("[libvpx-setup] " + msg, flush=True)


def cmake_quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace(";", "\\;") + '"'


def cmake_list(name, values):
    return "set(%s\n%s)\n" % (name, "".join("  %s\n" % cmake_quote(v) for v in values))


def sync_tree(src, dst):
    """Copy changed files from src to dst; leave identical files untouched."""
    copied = 0
    for root, dirs, names in os.walk(src):
        rel = os.path.relpath(root, src)
        out_dir = os.path.normpath(os.path.join(dst, rel))
        os.makedirs(out_dir, exist_ok=True)
        for name in names:
            s = os.path.join(root, name)
            d = os.path.join(out_dir, name)
            if os.path.exists(d) and filecmp.cmp(s, d, shallow=False):
                continue
            shutil.copy2(s, d)
            copied += 1
    return copied


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--build", required=True, help="libvpx build directory (Flower build/libvpx)")
    ap.add_argument("--inventory", required=True)
    args = ap.parse_args()
    snapshot = os.path.abspath(args.snapshot)
    build = os.path.abspath(args.build)
    scratch = build + ".configure"
    vpx_dir = os.path.join(snapshot, "platforms/media_backends/libvpx")
    make_dir = os.path.join(vpx_dir, "build/opera/unix")

    if os.path.isdir(scratch):
        shutil.rmtree(scratch)
    os.makedirs(scratch)
    # libvpx's configure and make take the toolchain from the environment;
    # keep it identical to the Flower job (no CC/CFLAGS overrides).
    env = {k: v for k, v in os.environ.items()
           if k not in ("CC", "CXX", "AS", "AR", "LD", "STRIP", "NM", "CFLAGS", "CXXFLAGS", "LDFLAGS", "ASFLAGS",
                        "MAKEFLAGS", "MFLAGS", "MAKELEVEL")}
    env["LC_ALL"] = "C"
    cmd = ["make", "-n", "V=1", "-C", make_dir, "VPX_DIR=" + vpx_dir, "VPX_TMP_DIR=" + scratch]
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
    with open(os.path.join(os.path.dirname(args.inventory), "libvpx-dry-run.log"), "w") as f:
        f.write("$ " + " ".join(cmd) + "\n" + proc.stdout + proc.stderr)
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout[-4000:] + proc.stderr[-4000:])
        raise SystemExit("[libvpx-setup] the libvpx Makefile failed (%d)" % proc.returncode)

    c_cmds, asm_cmds, ar_cmd, strip_cmd = [], [], None, None
    if "--target=generic-gnu" not in proc.stdout:
        raise SystemExit("[libvpx-setup] the libvpx Makefile did not select --target=generic-gnu")
    lines = proc.stdout.replace("\\\n", " ").splitlines()
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("strip "):
            strip_cmd = s
            continue
        try:
            words = shlex.split(s)
        except ValueError:
            continue
        if words[0] in ("gcc", "cc") and "-c" in words and "-o" in words:
            c_cmds.append(words)
        elif words[0] in ("yasm", "nasm", "as"):
            asm_cmds.append(words)
        elif words[0] == "ar" and words[2:3] == ["libvpx_g.a"]:
            ar_cmd = words
    if not c_cmds or asm_cmds or not ar_cmd or not strip_cmd:
        raise SystemExit("[libvpx-setup] unexpected dry-run output for generic-gnu (C %d, asm %d, ar %s, strip %s)"
                         % (len(c_cmds), len(asm_cmds), bool(ar_cmd), bool(strip_cmd)))

    def split(words):
        o = words.index("-o")
        obj, src = words[o + 1], words[-1]
        flags = [w for i, w in enumerate(words[1:], 1) if i not in (o, o + 1, len(words) - 1) and w != "-c"]
        return obj, src, flags

    c_flags = None
    c_sources, c_objects = [], []
    for words in c_cmds:
        obj, src, flags = split(words)
        flags = [("-I" + build) if f == "-I." else f for f in flags]
        if c_flags is None:
            c_flags = flags
        elif flags != c_flags:
            raise SystemExit("[libvpx-setup] libvpx C flags differ for %s" % src)
        c_sources.append(src if os.path.isabs(src) else os.path.join(build, src))
        c_objects.append(obj)
    members = list(ar_cmd[3:])
    known = set(c_objects)
    if set(members) != known or len(members) != len(known):
        raise SystemExit("[libvpx-setup] the libvpx archive members do not match the compiled objects")

    # Scratch paths in the commands become the final build directory.
    fix = lambda v: v.replace(scratch, build)
    c_flags = [fix(f) for f in c_flags]
    c_sources = [fix(s) for s in c_sources]

    copied = sync_tree(scratch, build)
    shutil.rmtree(scratch)
    log("configured %s (generic-gnu): %d C objects, %d file(s) updated" % (build, len(c_objects), copied))

    text = ["# Generated by libvpx_setup.py from the bundled libvpx Makefile. Do not edit.\n",
            cmake_list("PRESTO_VPX_C_FLAGS", c_flags),
            cmake_list("PRESTO_VPX_C_SOURCES", c_sources),
            cmake_list("PRESTO_VPX_C_OBJECTS", c_objects),
            cmake_list("PRESTO_VPX_MEMBERS", members),
            cmake_list("PRESTO_VPX_STRIP_COMMAND", [strip_cmd])]
    generated = sorted(os.path.join(root, n) for root, _, names in os.walk(build) for n in names
                       if n.endswith((".h", ".asm", ".c")) and os.path.dirname(os.path.join(root, n)) == build)
    text.append(cmake_list("PRESTO_VPX_GENERATED", generated))
    content = "".join(text)
    old = open(args.inventory).read() if os.path.exists(args.inventory) else None
    if old != content:
        with open(args.inventory, "w") as f:
            f.write(content)
    json.dump({"target": "generic-gnu", "c": len(c_objects), "asm": 0, "members": members},
              open(os.path.join(os.path.dirname(args.inventory), "libvpx-summary.json"), "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
