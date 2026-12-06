"""Dry-run the native libvpx Makefile and record compile and archive commands.
Intel uses x86_64-darwin12-gcc and Yasm. Apple silicon uses generic-gnu.
"""

import argparse
import filecmp
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from clean import clean

def log(msg):
    print("[libvpx-setup] " + msg, flush=True)


def cmake_quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace(";", "\\;") + '"'


def cmake_list(name, values):
    return "set(%s\n%s)\n" % (name, "".join("  %s\n" % cmake_quote(v) for v in values))


def sync_tree(src, dst):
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
    ap.add_argument("--build", required=True, help="libvpx build directory (the legacy tmp/slices/<arch>)")
    ap.add_argument("--inventory", required=True)
    ap.add_argument("--arch", choices=("x86_64", "arm64"), required=True)
    args = ap.parse_args()
    snapshot = os.path.abspath(args.snapshot)
    build = os.path.abspath(args.build)
    scratch_tmp = build + ".configure"
    scratch = os.path.join(scratch_tmp, "slices", args.arch)
    vpx_dir = os.path.join(snapshot, "platforms/media_backends/libvpx")
    make_dir = os.path.join(vpx_dir, "build/opera/unix")

    if os.path.isdir(scratch_tmp):
        clean(Path(snapshot).parent, ["build/libvpx.configure"])
    os.makedirs(scratch)
    placeholder = os.path.join(scratch, "libvpx.a")
    open(placeholder, "w").close()
    env = {k: v for k, v in os.environ.items()
           if k not in ("CC", "CXX", "AS", "AR", "LD", "STRIP", "NM", "CFLAGS", "CXXFLAGS", "LDFLAGS", "ASFLAGS",
                        "MAKEFLAGS", "MFLAGS", "MAKELEVEL", "ARCHS")}
    env["LC_ALL"] = "C"
    path = "/usr/bin/:/usr/local/bin:/opt/local/bin:" + env.get("PATH", "")
    cmd = ["/usr/bin/make", "-n", "V=1", "-C", make_dir, "PATH=" + path, "EXTRA_CFLAGS_OPTION=", "ARCHS=" + args.arch,
           "VPX_DIR=" + vpx_dir, "VPX_TMP_DIR=" + scratch_tmp]
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
    with open(os.path.join(os.path.dirname(args.inventory), "libvpx-dry-run.log"), "w") as f:
        f.write("$ " + " ".join(shlex.quote(c) for c in cmd) + "\n" + proc.stdout + proc.stderr)
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout[-4000:] + proc.stderr[-4000:])
        raise SystemExit("[libvpx-setup] the libvpx Makefile failed (%d)" % proc.returncode)
    os.remove(placeholder)
    for p in (os.path.join(scratch_tmp, "libvpx.a"),):
        if os.path.exists(p):
            os.remove(p)

    c_cmds, asm_cmds, ar_cmds, final_cmd = [], [], [], None
    for line in proc.stdout.replace("\\\n", " ").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            words = shlex.split(s)
        except ValueError:
            continue
        if not words:
            continue
        tool = os.path.basename(words[0])
        if tool in ("gcc", "cc", "clang") and "-c" in words and "-o" in words:
            c_cmds.append(words)
        elif tool == "yasm" and "-o" in words:
            asm_cmds.append(words)
        elif tool in ("ar", "libtool") and any(w.endswith("libvpx_g.a") for w in words):
            ar_cmds.append(words)
        elif words[:1] in (["cp"], ["strip"]) and "libvpx.a" in words and any(w.endswith("libvpx_g.a") for w in words):
            final_cmd = words
    # generic-gnu has no assembly; an x86 target would print yasm commands too.
    if not c_cmds or bool(asm_cmds) != (args.arch == "x86_64") or len(ar_cmds) != 1 or not final_cmd:
        raise SystemExit("[libvpx-setup] unexpected dry-run output (C %d, asm %d, ar %d, final %s)"
                         % (len(c_cmds), len(asm_cmds), len(ar_cmds), final_cmd))
    ar_cmd = ar_cmds[0]

    def split(words):
        o = words.index("-o")
        obj, src = words[o + 1], words[-1]
        flags = [w for i, w in enumerate(words[1:], 1) if i not in (o, o + 1, len(words) - 1) and w != "-c"]
        return obj, src, flags

    compiler = c_cmds[0][0]
    c_flags = None
    c_sources, c_objects = [], []
    for words in c_cmds:
        if words[0] != compiler:
            raise SystemExit("[libvpx-setup] libvpx compilers differ: %s vs %s" % (words[0], compiler))
        obj, src, flags = split(words)
        if c_flags is None:
            c_flags = flags
        elif flags != c_flags:
            raise SystemExit("[libvpx-setup] libvpx C flags differ for %s" % src)
        c_sources.append(src)
        c_objects.append(obj)
    asm_flags = None
    asm_sources, asm_objects = [], []
    for words in asm_cmds:
        obj, src, flags = split(words)
        if asm_flags is None:
            asm_flags = flags
        elif flags != asm_flags:
            raise SystemExit("[libvpx-setup] libvpx yasm flags differ for %s" % src)
        asm_sources.append(src)
        asm_objects.append(obj)
    if asm_flags is None:
        asm_flags = []
    idx = next(i for i, w in enumerate(ar_cmd) if w.endswith("libvpx_g.a"))
    members = list(ar_cmd[idx + 1:])
    known = set(c_objects) | set(asm_objects)
    if set(members) != known or len(members) != len(known):
        raise SystemExit("[libvpx-setup] the libvpx archive members do not match the compiled objects")

    # The slice paths in the commands become the libvpx build directory.
    fix = lambda v: v.replace(scratch, build)
    c_flags = [fix(f) for f in c_flags]
    asm_flags = [fix(f) for f in asm_flags]
    c_sources = [fix(s) for s in c_sources]
    asm_sources = [fix(s) for s in asm_sources]
    ar_cmd = [fix(w) for w in ar_cmd]
    final_cmd = [fix(w) for w in final_cmd]
    for v in c_flags + asm_flags + c_sources + asm_sources + ar_cmd + final_cmd:
        if scratch_tmp in v:
            raise SystemExit("[libvpx-setup] scratch path left in a command: " + v)

    copied = sync_tree(scratch, build)
    clean(Path(snapshot).parent, ["build/libvpx.configure"])
    log("configured %s: %d C, %d yasm objects, %d file(s) updated" % (build, len(c_objects), len(asm_objects), copied))

    def resolve(p):
        return p if os.path.isabs(p) else os.path.normpath(os.path.join(build, p))

    inc_re = re.compile(r'^\s*%include\s+"([^"]+)"', re.M)
    asm_deps = []
    for src in asm_sources:
        deps, todo, seen = [], [resolve(src)], set()
        while todo:
            cur = todo.pop()
            try:
                text = open(cur, encoding="latin-1").read()
            except OSError:
                continue
            for name in inc_re.findall(text):
                for base in (build, vpx_dir):
                    cand = os.path.normpath(os.path.join(base, name))
                    if os.path.exists(cand):
                        if cand not in seen:
                            seen.add(cand)
                            deps.append(cand)
                            todo.append(cand)
                        break
        asm_deps.append(sorted(deps))

    text = ["# Generated by libvpx_setup.py from the bundled libvpx Makefile. Do not edit.\n",
            cmake_list("PRESTO_VPX_CC", [compiler]),
            cmake_list("PRESTO_VPX_C_FLAGS", c_flags),
            cmake_list("PRESTO_VPX_ASM_FLAGS", asm_flags),
            cmake_list("PRESTO_VPX_C_SOURCES", [resolve(s) for s in c_sources]),
            cmake_list("PRESTO_VPX_C_OBJECTS", c_objects),
            cmake_list("PRESTO_VPX_ASM_SOURCES", [resolve(s) for s in asm_sources]),
            cmake_list("PRESTO_VPX_ASM_OBJECTS", asm_objects),
            cmake_list("PRESTO_VPX_MEMBERS", members),
            cmake_list("PRESTO_VPX_AR_COMMAND", ar_cmd),
            cmake_list("PRESTO_VPX_FINAL_COMMAND", final_cmd)]
    for i, deps in enumerate(asm_deps):
        text.append(cmake_list("PRESTO_VPX_ASM_DEPS_%d" % i, deps))
    generated = sorted(os.path.join(build, n) for n in os.listdir(build)
                       if n.endswith((".h", ".asm", ".c", ".mk")) and os.path.isfile(os.path.join(build, n)))
    text.append(cmake_list("PRESTO_VPX_GENERATED", generated))
    content = "".join(text)
    old = open(args.inventory).read() if os.path.exists(args.inventory) else None
    if old != content:
        with open(args.inventory, "w") as f:
            f.write(content)
    with open(os.path.join(os.path.dirname(args.inventory), "libvpx-summary.json"), "w") as f:
        json.dump({"arch": args.arch, "c": len(c_objects), "asm": len(asm_objects), "members": members,
                   "ar": ar_cmd, "final": final_cmd}, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
