"""Build-behaviour checks for the Linux ARM64 CMake port (review gate 1).

  verify.py stage  --workspace WS --output OUT.json
      The staged tree in WS/stage matches the payload and control files of the
      .deb in WS/packages (paths, types, modes, link targets, contents).
  verify.py noop   --port PORT --output OUT.json [--label NAME]
      Runs `cmake --build --preset release` on a built workspace. Passes only
      if Ninja runs nothing but the snapshot/generator check and no file in
      the build tree, stage or packages changes (mtime, size or presence).
  verify.py edits  --port PORT --output OUT.json
      Edit tests for a DISPOSABLE built workspace (the canonical tree of PORT
      is modified and restored): a module.sources edit, a canonical source
      edit, a deleted generated jumbo unit, a deleted generated header and a
      deleted libvpx configure output. Each must trigger exactly the expected
      regeneration and rebuild within one `cmake --build` invocation, and
      the following build must be a no-op.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_preset(port):
    return "linux_arm64" if os.path.basename(port) == "union" else "release"


def workspace(port):
    preset = build_preset(port)
    if preset == "release":
        return os.path.join(port, "out", "release")
    return os.path.join(port, "out", preset, "release")


def tree_state(ws):
    """(mtime_ns, size) of every file the build writes."""
    state = {}
    for top in ("build", "stage", "packages"):
        base = os.path.join(ws, top)
        for root, dirs, names in os.walk(base):
            for n in names:
                p = os.path.join(root, n)
                rel = os.path.relpath(p, ws)
                if rel in ("build/.ninja_log", "build/.ninja_deps"):
                    continue
                try:
                    st = os.lstat(p)
                except FileNotFoundError:
                    continue
                state[rel] = (st.st_mtime_ns, st.st_size)
    return state


def diff_state(a, b):
    added = sorted(set(b) - set(a))
    removed = sorted(set(a) - set(b))
    changed = sorted(p for p in set(a) & set(b) if a[p] != b[p])
    return {"added": added, "removed": removed, "changed": changed}


def build(port, log_path):
    t0 = time.time()
    proc = subprocess.run(["cmake", "--build", "--preset", build_preset(port)], cwd=port, capture_output=True, text=True)
    out = proc.stdout + proc.stderr
    with open(log_path, "w") as f:
        f.write(out)
    edges = re.findall(r"^\[\d+/\d+\] (.*)$", out, re.M)
    return {"rc": proc.returncode, "seconds": round(time.time() - t0, 1), "edges": edges,
            "reconfigured": "Re-running CMake" in out, "log": log_path}


SYNC_EDGE = "Syncing the source snapshot and checking generated sources"


def classify(edges):
    compiles = [e.split(" object ", 1)[1] for e in edges if e.startswith("Building ") and " object " in e]
    links = [e for e in edges if e.startswith("Linking ")]
    other = [e for e in edges if e not in links and not (e.startswith("Building ") and " object " in e)]
    return {"compiles": compiles, "links": links, "other": other}


def noop(port, out_dir, label):
    ws = workspace(port)
    before = tree_state(ws)
    res = build(port, os.path.join(out_dir, label + ".log"))
    after = tree_state(ws)
    d = diff_state(before, after)
    res["file_changes"] = d
    res["unexpected_edges"] = [e for e in res["edges"] if e != SYNC_EDGE]
    res["pass"] = res["rc"] == 0 and not res["unexpected_edges"] and not res["reconfigured"] \
        and not any(d.values())
    return res


def ninja_deps_users(build_dir, header):
    """Objects whose recorded dependencies include header."""
    out = subprocess.run(["ninja", "-C", build_dir, "-t", "deps"], capture_output=True, text=True).stdout
    users, current = set(), None
    for line in out.splitlines():
        if line and not line.startswith(" "):
            current = line.split(":", 1)[0]
        elif line.strip() == header and current and current.endswith(".o"):
            users.add(current)
    return users


def object_name(path):
    return path.rsplit("CMakeFiles/", 1)[-1]


def edits(port, out_dir):
    canonical = os.path.dirname(os.path.dirname(os.path.abspath(port)))
    ws = workspace(port)
    b = os.path.join(ws, "build")
    gen = os.path.join(b, "src")
    results = []

    def case(name, action, restore, expect):
        log_base = os.path.join(out_dir, name)
        pre = noop(port, out_dir, name + "-pre")
        detail = {"name": name, "pre_noop_pass": pre["pass"]}
        ctx = action()
        res = build(port, log_base + ".log")
        cls = classify(res["edges"])
        detail.update({"rc": res["rc"], "reconfigured": res["reconfigured"], "seconds": res["seconds"],
                       "compiles": cls["compiles"], "links": cls["links"], "other": cls["other"]})
        problems = expect(res, cls, ctx)
        after = noop(port, out_dir, name + "-post")
        detail["post_noop_pass"] = after["pass"]
        if not after["pass"]:
            problems.append("the build after the change was not a no-op: %s %s"
                            % (after["unexpected_edges"][:5], {k: v[:5] for k, v in after["file_changes"].items()}))
        if res["rc"] != 0:
            problems.append("build failed (see %s)" % res["log"])
        if restore:
            restore(ctx)
            rb = build(port, log_base + "-restore.log")
            detail["restore_rc"] = rb["rc"]
            detail["restore_compiles"] = classify(rb["edges"])["compiles"]
            final = noop(port, out_dir, name + "-restored-noop")
            detail["restored_noop_pass"] = final["pass"]
            if rb["rc"] != 0 or not final["pass"]:
                problems.append("restoring the change did not rebuild cleanly")
        detail["problems"] = problems
        detail["pass"] = not problems and pre["pass"]
        results.append(detail)
        print("%-28s %s %s" % (name, "PASS" if detail["pass"] else "FAIL", "; ".join(problems)[:300]), flush=True)

    def needs(cls, res, compiles_exact=None, compiles_superset=None, links=(), reconfigure=None, other=()):
        p = []
        got = sorted(object_name(c) for c in cls["compiles"])
        if compiles_exact is not None and got != sorted(compiles_exact):
            p.append("compiled %s, expected exactly %s" % (got, sorted(compiles_exact)))
        if compiles_superset is not None:
            exp = set(compiles_superset)
            if not exp <= set(got):
                p.append("missing rebuilds %s" % sorted(exp - set(got))[:10])
            if set(got) - exp:
                p.append("unexpected rebuilds %s" % sorted(set(got) - exp)[:10])
        for l in links:
            if not any(x.endswith(l) for x in cls["links"]):
                p.append("no relink of %s" % l)
        extra_links = [x for x in cls["links"] if not any(x.endswith(l) for l in links)]
        if extra_links:
            p.append("unexpected relinks %s" % extra_links)
        for o in other:
            if not any(o in x for x in cls["other"]):
                p.append("missing step '%s'" % o)
        if reconfigure is not None and res["reconfigured"] != reconfigure:
            p.append("reconfigure %s, expected %s" % (res["reconfigured"], reconfigure))
        return p

    jumbo_obj = "opera.dir/__/__/src/modules/debug/debug_jumbo.cpp.o"
    # CMake encodes parent components relative to the product subproject.
    product = os.path.join(port, "product" if build_preset(port) == "release" else "linux/product")
    source_root = os.path.relpath(os.path.join(ws, "source"), product).replace("../", "__/")
    tracer_obj = f"opera.dir/{source_root}/modules/debug/src/debug_tracer.cpp.o"
    package = "Packaging opera-next as deb"

    # 1. Manifest edit: compile debug_tracer.cpp on its own instead of in the
    #    debug jumbo unit. Inventory change -> reconfigure in the same build.
    manifest = os.path.join(canonical, "modules/debug/module.sources")

    def m_act():
        text = open(manifest).read()
        assert "src/debug_tracer.cpp\n" in text
        open(manifest, "w").write(text.replace("src/debug_tracer.cpp\n", "src/debug_tracer.cpp # [no-jumbo]\n"))
        return text

    def m_restore(text):
        open(manifest, "w").write(text)

    def m_expect(res, cls, ctx):
        p = needs(cls, res, compiles_exact=[jumbo_obj, tracer_obj], links=["bin/opera"], reconfigure=True,
                  other=[package])
        inv = open(os.path.join(b, "presto_setup/inventory.cmake")).read()
        if "/source/modules/debug/src/debug_tracer.cpp\"" not in inv:
            p.append("debug_tracer.cpp is not a separate inventory entry")
        if "debug_tracer.cpp" in open(os.path.join(gen, "modules/debug/debug_jumbo.cpp")).read():
            p.append("the regenerated jumbo unit still includes debug_tracer.cpp")
        return p

    case("manifest-edit", m_act, m_restore, m_expect)

    # 2. Canonical source edit: one object, one link.
    src = os.path.join(canonical, "modules/debug/src/debug_tracer.cpp")

    def s_act():
        text = open(src).read()
        open(src, "w").write(text + "\n// reunify edit test\n")
        return text

    def s_restore(text):
        open(src, "w").write(text)

    def s_expect(res, cls, ctx):
        return needs(cls, res, compiles_exact=[jumbo_obj], links=["bin/opera"], reconfigure=False, other=[package])

    case("source-edit", s_act, s_restore, s_expect)

    # 3. Deleted generated jumbo unit: regenerated identically, recompiled.
    jumbo = os.path.join(gen, "modules/debug/debug_jumbo.cpp")

    def j_act():
        h = sha256(jumbo)
        os.remove(jumbo)
        return h

    def j_expect(res, cls, h):
        p = needs(cls, res, compiles_exact=[jumbo_obj], links=["bin/opera"], reconfigure=False, other=[package])
        if not os.path.exists(jumbo) or sha256(jumbo) != h:
            p.append("debug_jumbo.cpp was not restored with the same content")
        return p

    case("deleted-generated-jumbo", j_act, None, j_expect)

    # 4. Deleted generated header outside the PCH (hardcoded searches).
    inl = os.path.join(gen, "adjunct/desktop_util/search/hardcoded_searches.inl")

    def h_act():
        users = ninja_deps_users(b, inl)
        h = sha256(inl)
        os.remove(inl)
        return {"users": sorted(object_name(u) for u in users), "sha": h}

    def h_expect(res, cls, ctx):
        p = []
        if not ctx["users"]:
            p.append("no object records hardcoded_searches.inl as a dependency")
        p += needs(cls, res, compiles_superset=ctx["users"], links=["bin/opera"], reconfigure=False, other=[package])
        if not os.path.exists(inl) or sha256(inl) != ctx["sha"]:
            p.append("hardcoded_searches.inl was not restored with the same content")
        return p

    case("deleted-generated-header", h_act, None, h_expect)

    # 5. Deleted libvpx configure output: reconfigure, rebuild libvpx users.
    rtcd = os.path.join(b, "libvpx/vpx_rtcd.h")

    def v_act():
        users = ninja_deps_users(b, rtcd)
        h = sha256(rtcd)
        os.remove(rtcd)
        return {"users": sorted(object_name(u) for u in users), "sha": h}

    def v_expect(res, cls, ctx):
        p = []
        got = set(object_name(c) for c in cls["compiles"])
        exp = set(ctx["users"]) | {u for u in got if u.startswith("libvpx_g.dir/")}
        if not ctx["users"]:
            p.append("no object records vpx_rtcd.h as a dependency")
        if not set(ctx["users"]) <= got:
            p.append("missing libvpx rebuilds %s" % sorted(set(ctx["users"]) - got)[:10])
        if got - set(ctx["users"]):
            p.append("unexpected rebuilds %s" % sorted(got - set(ctx["users"]))[:10])
        if not res["reconfigured"]:
            p.append("CMake did not reconfigure")
        if not any("Stripping libvpx.a" in x for x in cls["other"]):
            p.append("libvpx.a was not re-stripped")
        if not any(x.endswith("bin/opera") for x in cls["links"]):
            p.append("the browser was not relinked")
        if not os.path.exists(rtcd) or sha256(rtcd) != ctx["sha"]:
            p.append("vpx_rtcd.h was not restored with the same content")
        return p

    case("deleted-libvpx-header", v_act, None, v_expect)
    return results


def stage_check(ws):
    pk = os.path.join(ws, "packages")
    debs = [f for f in os.listdir(pk) if f.endswith(".deb")]
    if len(debs) != 1:
        return {"pass": False, "problem": "expected one .deb, found %s" % debs}
    deb = os.path.join(pk, debs[0])
    listing = subprocess.run(["dpkg-deb", "-c", deb], capture_output=True, text=True, check=True).stdout
    pkg = {}
    for line in listing.splitlines():
        m = re.match(r"^(\S+)\s+\S+\s+(\d+)\s+\S+\s+\S+\s+\./(.*?)(?: -> (.*))?$", line)
        if m and m.group(3).rstrip("/"):
            pkg[m.group(3).rstrip("/")] = (m.group(1), m.group(4))
    stage = os.path.join(ws, "stage")
    staged = {}
    for root, dirs, names in os.walk(stage):
        for n in dirs + names:
            p = os.path.join(root, n)
            rel = os.path.relpath(p, stage)
            if rel == "DEBIAN" or rel.startswith("DEBIAN/"):
                continue
            st = os.lstat(p)
            staged[rel] = st
    problems = []
    if set(pkg) != set(staged):
        problems.append({"only_package": sorted(set(pkg) - set(staged))[:20],
                         "only_stage": sorted(set(staged) - set(pkg))[:20]})
    import stat as st_mod
    mode_diffs = [p for p in set(pkg) & set(staged) if pkg[p][0] != st_mod.filemode(staged[p].st_mode)]
    if mode_diffs:
        problems.append({"mode_differences": sorted(mode_diffs)[:20]})
    # Contents: extract and compare hashes of regular files.
    tmp = os.path.join(ws, "evidence", ".stage-extract")
    if os.path.isdir(tmp):
        subprocess.run(["rm", "-rf", "--", tmp], check=True)
    os.makedirs(tmp)
    subprocess.run(["dpkg-deb", "-R", deb, tmp], check=True)
    content_diffs = []
    for root, dirs, names in os.walk(tmp):
        for n in names:
            p = os.path.join(root, n)
            rel = os.path.relpath(p, tmp)
            q = os.path.join(stage, rel)
            if os.path.islink(p):
                if not os.path.islink(q) or os.readlink(p) != os.readlink(q):
                    content_diffs.append(rel)
            elif not os.path.isfile(q) or sha256(p) != sha256(q):
                content_diffs.append(rel)
    subprocess.run(["rm", "-rf", "--", tmp], check=True)
    if content_diffs:
        problems.append({"content_differences": content_diffs[:20]})
    return {"pass": not problems, "deb": deb, "entries": len(pkg), "problems": problems}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stage")
    s.add_argument("--workspace", required=True)
    s.add_argument("--output", required=True)
    n = sub.add_parser("noop")
    n.add_argument("--port", required=True)
    n.add_argument("--output", required=True)
    n.add_argument("--label", default="noop")
    e = sub.add_parser("edits")
    e.add_argument("--port", required=True)
    e.add_argument("--output", required=True)
    args = ap.parse_args()
    out_dir = os.path.dirname(os.path.abspath(args.output))
    os.makedirs(out_dir, exist_ok=True)
    if args.cmd == "stage":
        r = stage_check(os.path.abspath(args.workspace))
        ok = r["pass"]
    elif args.cmd == "noop":
        r = noop(os.path.abspath(args.port), out_dir, args.label)
        ok = r["pass"]
        print("no-op build: %s (edges %s, file changes %s)" % ("PASS" if ok else "FAIL", r["edges"],
                                                               {k: len(v) for k, v in r["file_changes"].items()}))
    else:
        r = edits(os.path.abspath(args.port), out_dir)
        ok = all(c["pass"] for c in r)
    with open(args.output, "w") as f:
        json.dump(r, f, indent=1)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
