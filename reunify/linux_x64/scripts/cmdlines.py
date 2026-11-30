"""Compare the legacy Flower command lines with the CMake build's.

  cmdlines.py --legacy-log LEG/build.log --legacy-root LEG --cmake-build B
              --snapshot S --setup-commands B/presto_setup/generator-commands.json
              --output OUT.json

Legacy commands come from Flower's build.log (it logs every command it runs,
relative to the checkout root). CMake commands come from ``ninja -t commands``
for the ``stage`` target and from presto_setup.py's record of the generator
commands it ran. Paths are normalized to roles (SRC: checkout root or
snapshot, GEN: generated sources, OBJ: Flower object root, BIN: binaries,
ETC: buildroot/etc, VPX: libvpx build directory, PKG: packages directory,
BUILD: build root) so the argument lists can be compared exactly, in order.

Compared:
  * every compile: compiler, source and the complete flag list. Dependency
    file options (-MMD; -MD -MT -MF) are dropped: they only name the
    dependency file, and CMake's Ninja rule supplies its own.
  * every PCH compile (core/<stem>.h.gch per binary), flags in full.
  * every link: compiler flags and libraries in order, and the object order.
  * the generator commands: system defines, hardcore steps, hardcoded
    searches, char tables, encoding.bin, language files and Paxage.
libvpx's own make prints abbreviated commands in the legacy log; libvpx is
compared by archive members in compare_deb.py's libvpx check instead.
"""

import argparse
import json
import os
import re
import shlex
import subprocess
import sys

DEP_FLAGS_WITH_ARG = ("-MT", "-MF", "-MQ")


class Roles:
    def __init__(self, pairs, relative_role=None):
        self.pairs = sorted(pairs, key=lambda p: -len(p[0]))  # longest prefix first
        self.relative_role = relative_role

    def path(self, p):
        p = os.path.normpath(p)
        for prefix, role in self.pairs:
            if p == prefix:
                return role
            if p.startswith(prefix + "/"):
                return role + "/" + p[len(prefix) + 1:]
        if self.relative_role and not os.path.isabs(p):
            return self.relative_role if p == "." else self.relative_role + "/" + p
        return p

    def flag(self, f):
        for opt in ("-I", "-L", "-Wl,-Map,", "--outroot=", "--platform_product_config="):
            if f.startswith(opt) and len(f) > len(opt):
                return opt + self.path(f[len(opt):])
        if f in ("build", "packages") and self.relative_role:
            return self.path(f)
        if f.startswith("/") or f.startswith(("build/", "packages/")) or (
                self.relative_role and "/" in f and not f.startswith("-") and "=" not in f and "," not in f):
            return self.path(f)
        return f


def drop_dep_flags(words):
    out, skip = [], False
    for w in words:
        if skip:
            skip = False
            continue
        if w in ("-MMD", "-MD"):
            continue
        if w in DEP_FLAGS_WITH_ARG:
            skip = True
            continue
        out.append(w)
    return out


def split_segments(cmd):
    """Split a shell command into simple commands on && (Ninja wraps)."""
    segs, cur = [], []
    for w in shlex.split(cmd):
        if w == "&&":
            if cur:
                segs.append(cur)
            cur = []
        else:
            cur.append(w)
    if cur:
        segs.append(cur)
    return [s for s in segs if s and s != [":"]]


def generator_key(argv):
    """Identify a generator command independent of paths."""
    joined = " ".join(argv)
    if "operasetup.py" in joined:
        for w in argv:
            if w.startswith("--generate_"):
                return "hardcore:" + w[len("--generate_"):]
        if "--selftest" in argv:
            return "hardcore:selftest"
    if "generate_hardcoded_searches.py" in joined:
        return "hardcoded_searches"
    if "-dM" in argv and "-E" in argv:
        return "compilerdefines"
    if "chrtblgen.py" in joined:
        return "chartables"
    if "gettablelist.pl" in joined:
        return "encoding.bin"
    if "makelang.pl" in joined and "-o" in argv:
        return "lng:" + argv[argv.index("-o") + 1].rsplit("/", 1)[-1]
    if argv and argv[0].endswith("platforms/paxage/package"):
        return "paxage"
    return None


def norm_argv(argv, roles):
    out = []
    for i, w in enumerate(argv):
        if i == 0 and w.startswith("/usr/bin/"):
            out.append(os.path.basename(w))
        else:
            out.append(roles.flag(w))
    return out


def parse_legacy(log_path, root):
    roles = Roles([("build/src", "GEN"), ("build/obj", "OBJ"), ("build/bin", "BIN"), ("build/etc", "ETC"),
                   ("build/libvpx", "VPX"), ("packages", "PKG"), ("build", "BUILD"),
                   (root + "/build/src", "GEN"), (root + "/build/etc", "ETC"), (root + "/build/libvpx", "VPX"),
                   (root + "/build", "BUILD"), (root + "/packages", "PKG"), (root, "SRC")], relative_role="SRC")
    compiles, pchs, links, gens = {}, {}, {}, {}
    with open(log_path, encoding="utf-8", errors="replace") as f:
        lines = [l.rstrip("\n") for l in f]
    for line in lines:
        if not line or line[0] in " \t":
            continue
        m = re.match(r"^(g\+\+|gcc) -c -o (\S+) (\S+) (.*)$", line)
        if m:
            comp, target, src, rest = m.groups()
            flags = [roles.flag(w) for w in drop_dep_flags(shlex.split(rest))]
            binary = target.split("/")[2]
            if target.endswith(".gch"):
                pchs["%s:%s" % (binary, roles.path(src))] = {"compiler": comp, "flags": flags}
            else:
                compiles[(binary, roles.path(src))] = {"compiler": comp, "flags": flags, "object": target}
            continue
        m = re.match(r"^g\+\+ -o build/bin/(\S+) @(\S+) (.*)$", line)
        if m:
            binary, listfile, rest = m.groups()
            with open(os.path.join(root, listfile)) as lf:
                objs = [l.strip() for l in lf if l.strip()]
            links[binary] = {"flags": [roles.flag(w) for w in shlex.split(rest)], "objects": objs}
            continue
        try:
            if line.startswith("cd ") and " && " in line:
                argv = shlex.split(line.split(" && ", 1)[1])
            else:
                argv = shlex.split(line)
        except ValueError:
            continue
        key = generator_key(argv) if argv else None
        if key:
            gens[key] = norm_argv(argv, roles)
    by_obj = {v["object"]: src for (b, src), v in compiles.items()}
    for binary, info in links.items():
        info["sources"] = [by_obj.get(o, roles.path(o)) for o in info.pop("objects")]
    return compiles, pchs, links, gens


def parse_cmake(build, snapshot, setup_commands):
    ws = os.path.dirname(build)
    roles = Roles([(snapshot, "SRC"), (build + "/src", "GEN"), (build + "/obj", "OBJ"), (build + "/bin", "BIN"),
                   (build + "/etc", "ETC"), (build + "/libvpx", "VPX"), (ws + "/packages", "PKG"),
                   (build, "BUILD")])
    # Commands that run from the snapshot root use snapshot-relative paths.
    rel_roles = Roles(roles.pairs, relative_role="SRC")
    text = subprocess.run(["ninja", "-C", build, "-t", "commands", "stage"], capture_output=True, text=True,
                          check=True).stdout
    compiles, pchs, links, gens = {}, {}, {}, {}
    obj_src = {}
    for cmd in text.splitlines():
        cwd = None
        for seg in split_segments(cmd):
            exe = os.path.basename(seg[0])
            if seg[0] == "cd" and len(seg) == 2:
                cwd = seg[1]
                continue
            if exe in ("g++", "gcc", "c++", "cc") and "-c" in seg and "-o" in seg:
                o = seg.index("-o")
                target = seg[o + 1]
                if target.endswith(".gch"):
                    src = seg[o + 2]
                    flags = [roles.flag(w) for w in drop_dep_flags(seg[o + 3:])]
                    binary = os.path.relpath(target, build + "/obj").split("/")[0]
                    pchs["%s:%s" % (binary, roles.path(src))] = {"compiler": exe, "flags": flags}
                    continue
                if "/libvpx_g.dir/" in target:
                    continue
                c = seg.index("-c")
                src = seg[c + 1]
                rest = [w for i, w in enumerate(seg[1:], 1) if i not in (o, o + 1, c, c + 1)]
                flags = [roles.flag(w) for w in drop_dep_flags(rest)]
                m = re.search(r"product/([^/]+)/CMakeFiles/", target)
                ident = m.group(1) if m else "?"
                compiles[(ident, roles.path(src))] = {"compiler": exe, "flags": flags, "object": target}
                obj_src[os.path.normpath(os.path.join(build, target))] = roles.path(src)
            elif exe in ("g++", "c++") and "-o" in seg and "-c" not in seg:
                o = seg.index("-o")
                binary = os.path.basename(seg[o + 1])
                # The executable rule puts the objects before "-o <target>",
                # the shared-library rule after it.
                words = seg[1:o] + seg[o + 2:]
                objs = [w for w in words if w.endswith(".o")]
                flags = [w for w in words if not w.endswith(".o") and not w.endswith("libvpx.a")]
                last_obj = max([i for i, w in enumerate(words) if w.endswith(".o")] or [-1])
                vpx = [i for i, w in enumerate(words) if w.endswith("libvpx.a")]
                links[binary] = {"flags": [roles.flag(w) for w in flags], "objects": objs,
                                 "libvpx_after_objects": bool(vpx) and all(i > last_obj for i in vpx)}
            elif "stage.py" in " ".join(seg[:2]) and "--" in seg:
                pax = seg[seg.index("--") + 1:]
                pax = pax[:-1] + ["--clean", "never", pax[-1]]  # as stage.py runs it
                gens["paxage"] = ["SRC/platforms/paxage/package"] + [rel_roles.flag(w) for w in pax]
            else:
                key = generator_key(seg)
                if key:
                    gens[key] = norm_argv(seg, rel_roles if cwd == snapshot else roles)
    for binary, info in links.items():
        info["sources"] = [obj_src.get(os.path.normpath(os.path.join(build, o)), o) for o in info.pop("objects")]
    if setup_commands and os.path.exists(setup_commands):
        for c in json.load(open(setup_commands)).values():
            key = generator_key(c["argv"])
            if key:
                gens[key] = norm_argv(c["argv"], rel_roles)
    return compiles, pchs, links, gens


IDENT_TO_BINARY = {"opera": "opera", "gtk2": "liboperagtk2.so", "gtk3": "liboperagtk3.so",
                   "pluginwrapper": "operapluginwrapper-native", "autoupdatechecker": "opera_autoupdatechecker"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--legacy-log", required=True)
    ap.add_argument("--legacy-root", required=True)
    ap.add_argument("--cmake-build", required=True)
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--setup-commands")
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    root = os.path.abspath(args.legacy_root)
    lc, lp, ll, lg = parse_legacy(args.legacy_log, root)
    cc, cp, cl, cg = parse_cmake(os.path.abspath(args.cmake_build), os.path.abspath(args.snapshot),
                                 args.setup_commands)
    cc = {(IDENT_TO_BINARY.get(i, i), s): v for (i, s), v in cc.items()}
    norm_comp = lambda c: {"c++": "g++", "cc": "gcc"}.get(c, c)
    result = {}
    ok = True

    keys_l, keys_c = set(lc), set(cc)
    only_l = sorted("%s:%s" % k for k in keys_l - keys_c)
    only_c = sorted("%s:%s" % k for k in keys_c - keys_l)
    flag_diffs = [{"binary": k[0], "source": k[1], "legacy": [lc[k]["compiler"]] + lc[k]["flags"],
                   "cmake": [norm_comp(cc[k]["compiler"])] + cc[k]["flags"]}
                  for k in sorted(keys_l & keys_c)
                  if norm_comp(lc[k]["compiler"]) != norm_comp(cc[k]["compiler"]) or lc[k]["flags"] != cc[k]["flags"]]
    per_binary = {}
    for b, _s in keys_l:
        per_binary.setdefault(b, [0, 0])[0] += 1
    for b, _s in keys_c:
        per_binary.setdefault(b, [0, 0])[1] += 1
    result["compiles"] = {"per_binary_legacy_cmake": per_binary, "compared": len(keys_l & keys_c),
                          "only_legacy": only_l, "only_cmake": only_c,
                          "flag_difference_count": len(flag_diffs), "flag_differences": flag_diffs[:50]}
    ok &= not only_l and not only_c and not flag_diffs

    pd = [{"pch": k, "legacy": lp.get(k), "cmake": cp.get(k)} for k in sorted(set(lp) | set(cp))
          if k not in lp or k not in cp or lp[k]["flags"] != cp[k]["flags"]]
    result["pch"] = {"legacy": sorted(lp), "cmake": sorted(cp), "differences": pd}
    ok &= not pd

    result["links"] = {}
    for binary in sorted(set(ll) | set(cl)):
        a, b = ll.get(binary), cl.get(binary)
        entry = {"present": [a is not None, b is not None]}
        if a and b:
            entry["flags_and_libraries_equal"] = a["flags"] == b["flags"]
            entry["flags"] = a["flags"] if entry["flags_and_libraries_equal"] else {"legacy": a["flags"], "cmake": b["flags"]}
            la = [s for s in a["sources"] if not s.endswith("libvpx.a")]
            lb = b["sources"]
            entry["objects"] = [len(la), len(lb)]
            entry["object_order_equal"] = la == lb
            if not entry["object_order_equal"]:
                first = next((i for i, (x, y) in enumerate(zip(la, lb)) if x != y), min(len(la), len(lb)))
                entry["first_order_difference"] = {"index": first, "legacy": la[first:first + 3], "cmake": lb[first:first + 3]}
            vpx_legacy = [i for i, s in enumerate(a["sources"]) if s.endswith("libvpx.a")]
            entry["libvpx"] = {"legacy_list_position": vpx_legacy, "legacy_list_length": len(a["sources"]),
                               "cmake_after_objects": b["libvpx_after_objects"]}
            if vpx_legacy:
                ok &= vpx_legacy == [len(a["sources"]) - 1] and b["libvpx_after_objects"]
            ok &= entry["flags_and_libraries_equal"] and entry["object_order_equal"]
        else:
            ok = False
        result["links"][binary] = entry

    gen = {}
    for key in sorted(set(lg) | set(cg)):
        a, b = lg.get(key), cg.get(key)
        e = {"legacy": a, "cmake": b}
        if a and b and key == "paxage" and "--clean" in b:
            i = b.index("--clean")
            e["equal"] = a == b[:i] + b[i + 2:]
            e["known_delta"] = "stage.py adds --clean never to keep the staging tree for stage/"
        else:
            e["equal"] = a == b
        gen[key] = e
    result["generators"] = gen
    gen_bad = [k for k, e in gen.items() if not e["equal"]]
    ok &= not gen_bad
    result["verdict"] = "match" if ok else "differences"
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    with open(args.output, "w") as f:
        json.dump(result, f, indent=1)
    print("compiles compared: %d %s (only legacy %d, only cmake %d, flag differences %d)"
          % (result["compiles"]["compared"], per_binary, len(only_l), len(only_c), len(flag_diffs)))
    print("pch: %d legacy, %d cmake, %d differences" % (len(lp), len(cp), len(pd)))
    for b, e in result["links"].items():
        print("link %-28s flags+libs equal %s, objects %s, order equal %s, libvpx %s"
              % (b, e.get("flags_and_libraries_equal"), e.get("objects"), e.get("object_order_equal"), e.get("libvpx")))
    print("generators: %d compared, differing: %s" % (len(gen), gen_bad or "none"))
    print("verdict: " + result["verdict"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
