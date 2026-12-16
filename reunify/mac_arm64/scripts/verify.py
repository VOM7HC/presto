"""Workspace checks of the macOS ARM64 port.

  stage   stage/Opera.app equals the assembled bundle and the DMG payload
          (paths, types, modes, symlink targets, contents), and the DMG has the
          Applications link.
  noop    Run `cmake --build --preset release` again and fail if any file in
          source/, build/, stage/ or packages/ was created, removed or
          rewritten (Xcode's own build database and the setup logs excepted),
          or if the build log shows a compile, link, copy or strip task.
  edits   In a disposable, already built port (scripts/edit_workspace.sh):
          a manifest edit adding a source, a deleted generated source, a source
          edit and a deleted generated libvpx header. Each is followed by one
          build that must run exactly the expected work in that invocation
          (the new or regenerated object compiled, the framework relinked, the
          DMG rebuilt), and then by a no-op check. CMake's Xcode generator gives
          the project objects new IDs on every regeneration and Xcode names the
          objects of sources that share a base name within a target after those
          IDs, so an edit that regenerates the product project also recompiles
          those sources (same commands, same objects); they are listed
          separately. Any other unexpected compile fails the test.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage as stage_mod  # noqa: E402

AREAS = ("source", "build", "stage", "packages")
# Bookkeeping rewritten by every invocation: Xcode's build database and
# description cache, the setup step logs, and macOS Finder metadata.
VOLATILE = re.compile(r"(/XCBuildData/|/presto_setup/logs/|/\.DS_Store$|/CMakeFiles/CMakeConfigureLog\.yaml$)")
WORK_TASKS = re.compile(r"^(CompileC|ProcessPCH\+?\+?|Ld|Libtool|Strip|CpResource|ProcessInfoPlistFile|"
                        r"SetMode|SetOwnerAndGroup|SymLink|Touch|CopyPlistFile|ProcessProductPackaging) ", re.M)


def log(msg):
    print("[verify] " + msg, flush=True)


def build_preset(port):
    return "mac_arm64" if os.path.basename(port) == "union" else "release"


def workspace(port):
    preset = build_preset(port)
    if preset == "release":
        return os.path.join(port, "out", "release")
    return os.path.join(port, "out", preset, "release")


def tree_state(ws):
    state = {}
    for area in AREAS:
        root = os.path.join(ws, area)
        for dirpath, dirs, files in os.walk(root):
            for name in files + [d for d in dirs if os.path.islink(os.path.join(dirpath, d))]:
                p = os.path.join(dirpath, name)
                if VOLATILE.search(p):
                    continue
                st = os.lstat(p)
                state[os.path.relpath(p, ws)] = (st.st_mtime_ns, st.st_ino, st.st_size,
                                                 os.readlink(p) if os.path.islink(p) else None)
    return state


def build_env():
    env = dict(os.environ)
    env.setdefault("PERL5LIB", os.path.expanduser("~/perl5/lib/perl5"))
    return env


def run_build(port, logfile, cmake):
    t0 = time.time()
    with open(logfile, "w") as f:
        rc = subprocess.run([cmake, "--build", "--preset", build_preset(port)], cwd=port, stdout=f, stderr=subprocess.STDOUT,
                            env=build_env()).returncode
    text = open(logfile, encoding="utf-8", errors="replace").read()
    # The product project's xcodebuild log (scripts/product_build.py) holds the
    # compile, link and copy tasks; keep a copy next to the driver log.
    product_log = os.path.join(workspace(port), "build/presto_setup/logs/product-build.log")
    if os.path.exists(product_log):
        dest = logfile.replace("-build.log", "-product-build.log")
        if subprocess.run(["cp", "-c", product_log, dest], capture_output=True).returncode != 0:  # APFS clone
            shutil.copy(product_log, dest)
        text += "\n" + open(product_log, encoding="utf-8", errors="replace").read()
    return rc, text, round(time.time() - t0, 1)


def compiled_sources(text):
    return sorted({m.group(1) for m in re.finditer(r"^CompileC \S+ (\S+) normal", text, re.M)})


def linked(text):
    return sorted({m.group(1) for m in re.finditer(r"^Ld (\S+) normal", text, re.M)})


def noop(port, cmake, outdir, label="noop"):
    ws = workspace(port)
    os.makedirs(outdir, exist_ok=True)
    before = tree_state(ws)
    rc, text, secs = run_build(port, os.path.join(outdir, label + "-build.log"), cmake)
    after = tree_state(ws)
    created = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    rewritten = sorted(p for p in set(before) & set(after) if before[p] != after[p])
    tasks = WORK_TASKS.findall(text)
    res = {"exit": rc, "seconds": secs, "files_checked": len(before), "created": created[:50],
           "removed": removed[:50], "rewritten": rewritten[:50],
           "counts": {"created": len(created), "removed": len(removed), "rewritten": len(rewritten)},
           "work_tasks": sorted(set(tasks)), "stage_up_to_date": "stage and DMG are up to date" in text,
           "setup_unchanged": "inventory unchanged" in text and "0 changed snapshot file(s)" in text}
    res["pass"] = (rc == 0 and not created and not removed and not rewritten and not tasks
                   and res["stage_up_to_date"] and res["setup_unchanged"])
    log("%s: %s (%d files checked, %d created, %d removed, %d rewritten, tasks %s, %.1fs)"
        % (label, "PASS" if res["pass"] else "FAIL", len(before), len(created), len(removed), len(rewritten),
           res["work_tasks"], secs))
    return res


def check_stage(ws, outdir):
    app = os.path.join(ws, "build", "products", "Release", "Opera.app")
    staged = os.path.join(ws, "stage", "Opera.app")
    dmg = os.path.join(ws, "packages", "Opera-macos-arm64.dmg")
    d_app, _ = stage_mod.digest(app, {})
    d_stage, _ = stage_mod.digest(staged, {})
    mnt = tempfile.mkdtemp(prefix="presto-verify-")
    subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen", "-mountpoint", mnt, dmg],
                   check=True, capture_output=True)
    try:
        d_dmg, _ = stage_mod.digest(os.path.join(mnt, "Opera.app"), {})
        apps = os.path.join(mnt, "Applications")
        link_ok = os.path.islink(apps) and os.readlink(apps) == "/Applications"
        top = sorted(os.listdir(mnt))
    finally:
        subprocess.run(["hdiutil", "detach", mnt], capture_output=True)
        os.rmdir(mnt)
    sha = stage_mod.sha256(dmg)
    recorded = open(dmg + ".sha256").read().split()[0]
    res = {"assembled_digest": d_app, "stage_digest": d_stage, "dmg_payload_digest": d_dmg,
           "applications_link": link_ok, "dmg_top_level": top, "dmg_sha256": sha, "recorded_sha256": recorded}
    res["pass"] = d_app == d_stage == d_dmg and link_ok and sha == recorded
    json.dump(res, open(os.path.join(outdir, "stage-check.json"), "w"), indent=1)
    log("stage: %s" % ("PASS" if res["pass"] else "FAIL"))
    return res


def same_basename_sources(inventory):
    """Sources sharing a base name with another source of the same target."""
    text = open(inventory).read()
    dup = set()
    for m in re.finditer(r"set\(PRESTO_(FRAMEWORK|APP|PLUGINWRAPPER)_SOURCES\n(.*?)\)\n", text, re.S):
        paths = re.findall(r'"([^"]+)"', m.group(2))
        seen = {}
        for p in paths:
            seen.setdefault(os.path.splitext(os.path.basename(p))[0], []).append(p)
        for group in seen.values():
            if len(group) > 1:
                dup.update(group)
    return dup


def libvpx_phases(text):
    """Names of the custom-command phases Xcode ran in the libvpx target.

    CMake's Xcode generator names a custom-command phase after its output up to
    CMake 3.x ("PhaseScriptExecution Generate\\ <abs>/libvpx/vp8/x.c.o ...") and
    after its COMMENT in CMake 4.5 ("PhaseScriptExecution [CC]\\ vp8/x.c.o ...",
    "[AR]\\ libvpx_g.a,\\ [CP]\\ libvpx.a\\ <\\ libvpx_g.a"). Both are reduced to the
    object or archive path relative to build/libvpx, so a count works with either.
    """
    names = set()
    for m in re.finditer(r"^PhaseScriptExecution (.+?) /\S+\.sh \(in target 'libvpx' ", text, re.M):
        name = m.group(1).replace("\\ ", " ")
        for prefix in ("Generate ", "[CC] ", "[AS] "):
            if name.startswith(prefix):
                name = name[len(prefix):]
                break
        if "/libvpx/" in name and not name.startswith("CMakeFiles/"):
            name = name.split("/libvpx/", 1)[1] if name.startswith("/") else name
        names.add(name)
    return names


def edits(port, cmake, outdir):
    """Edit tests in a disposable port; the canonical tree is the port's checkout."""
    ws = workspace(port)
    canonical = os.path.dirname(os.path.dirname(port))
    snapshot = os.path.join(ws, "source")
    framework_bin = os.path.join(ws, "build/products/Release/Opera.app/Contents/Frameworks/Opera.framework/Versions/A/Opera")
    dmg_sha = lambda: open(os.path.join(ws, "packages/Opera-macos-arm64.dmg.sha256")).read().split()[0]
    os.makedirs(outdir, exist_ok=True)
    results = []

    def step(name, expect_compiled, expect_link, extra=None, regenerates=False):
        before_sha = dmg_sha()
        before_fw = os.stat(framework_bin).st_mtime_ns
        rc, text, secs = run_build(port, os.path.join(outdir, name + "-build.log"), cmake)
        comp = compiled_sources(text)
        lk = linked(text)
        r = {"name": name, "exit": rc, "seconds": secs, "compiled": comp, "linked": lk,
             "expected_compiled": expect_compiled, "framework_relinked": os.stat(framework_bin).st_mtime_ns != before_fw,
             "dmg_rebuilt": dmg_sha() != before_sha,
             "product_reconfigured": "reconfiguring the product project" in text or "-- Generating done" in text}
        dups = same_basename_sources(os.path.join(ws, "build/presto_setup/inventory.cmake")) if regenerates else set()
        r["regenerated_object_names"] = sorted(c for c in comp if c in dups and c not in expect_compiled)
        r["unexpected_compiled"] = sorted(c for c in comp if c not in expect_compiled and c not in dups)
        r["missing_compiled"] = sorted(c for c in expect_compiled if c not in comp)
        ok = rc == 0 and not r["unexpected_compiled"] and not r["missing_compiled"] and r["dmg_rebuilt"]
        if regenerates:
            ok = ok and r["product_reconfigured"]
        if expect_link:
            ok = ok and r["framework_relinked"] and any("Opera.framework" in x for x in lk)
        if extra:
            ok = extra(r, text) and ok
        r["rebuild_pass"] = ok
        r["noop_after"] = noop(port, cmake, outdir, name + "-noop")
        r["pass"] = ok and r["noop_after"]["pass"]
        log("%s: %s (compiled %d: expected %s, same-basename after regeneration %d, unexpected %s; linked %s;"
            " dmg rebuilt %s; %.1fs)"
            % (name, "PASS" if r["pass"] else "FAIL", len(comp), [os.path.basename(c) for c in expect_compiled],
               len(r["regenerated_object_names"]), [os.path.basename(c) for c in r["unexpected_compiled"]][:6],
               [os.path.basename(x) for x in lk], r["dmg_rebuilt"], secs))
        results.append(r)

    # 1. Manifest edit: a new framework source listed in platforms/mac/module.sources.
    probe_rel = "platforms/mac/util/presto_edit_probe.cpp"
    with open(os.path.join(canonical, probe_rel), "w") as f:
        f.write('#include "core/pch.h"\n\nint presto_edit_probe_marker() { return 4242; }\n')
    with open(os.path.join(canonical, "platforms/mac/module.sources"), "a") as f:
        f.write("util/presto_edit_probe.cpp\n")
    subprocess.run(["git", "add", probe_rel, "platforms/mac/module.sources"], cwd=canonical, check=True)

    # Xcode writes the framework's link file list from the Sources phase; the
    # link map is no proof here because the linker leaves a fully
    # dead-stripped object (the probe's one hidden, unused function) out of it.
    linkfilelist = os.path.join(ws, "build/product/build/OperaFramework.build/Release/Objects-normal/arm64/"
                                "Opera.LinkFileList")

    def probe_linked(r, text):
        r["probe_in_link_file_list"] = any(l.strip().endswith("/presto_edit_probe.o")
                                           for l in open(linkfilelist, errors="replace"))
        return r["probe_in_link_file_list"]
    step("manifest-edit", [os.path.join(snapshot, probe_rel)], True, probe_linked, regenerates=True)

    # 2. Deleted generated source (a generated message table compiled into the framework).
    gen_rel = "modules/hardcore/src/generated/g_message_hardcore_messages.cpp"
    gen = os.path.join(snapshot, gen_rel)
    content = open(gen, "rb").read()
    os.remove(gen)

    def regenerated(r, text):
        r["regenerated_identical"] = os.path.exists(gen) and open(gen, "rb").read() == content
        return r["regenerated_identical"]
    step("deleted-generated-source", [gen], True, regenerated)

    # 3. Source edit in the canonical tree.
    src_rel = "platforms/mac/util/presto_edit_probe.cpp"
    with open(os.path.join(canonical, src_rel), "a") as f:
        f.write("int presto_edit_probe_second() { return 4343; }\n")
    step("source-edit", [os.path.join(snapshot, src_rel)], True)

    # 4. Deleted generated libvpx header: the product project reconfigures,
    # libvpx's configure step writes it again, libvpx rebuilds, the framework relinks.
    hdr = os.path.join(ws, "build/libvpx/vpx_config.h")
    hdr_content = open(hdr, "rb").read()
    os.remove(hdr)

    def vpx_rebuilt(r, text):
        r["libvpx_header_identical"] = os.path.exists(hdr) and open(hdr, "rb").read() == hdr_content
        phases = libvpx_phases(text)
        r["libvpx_c_compiles"] = len({n for n in phases if n.endswith(".c.o")})
        r["libvpx_archived"] = any(n in ("libvpx.a", "libvpx_g.a") or "libvpx_g.a" in n for n in phases)
        # Every libvpx object the dry run lists (generic-gnu: C only) is rebuilt.
        summary = json.load(open(os.path.join(ws, "build/presto_setup/libvpx-summary.json")))
        r["libvpx_expected_compiles"] = summary["c"] + summary["asm"]
        return (r["libvpx_header_identical"] and r["libvpx_c_compiles"] == r["libvpx_expected_compiles"]
                and r["libvpx_archived"])
    step("deleted-libvpx-header", [], True, vpx_rebuilt, regenerates=True)

    out = {"results": results, "pass": all(r["pass"] for r in results)}
    json.dump(out, open(os.path.join(outdir, "edits.json"), "w"), indent=1)
    log("edits: %s" % ("PASS" if out["pass"] else "FAIL"))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("stage", "noop", "edits"))
    ap.add_argument("--port", required=True)
    ap.add_argument("--output", required=True, help="output directory")
    ap.add_argument("--cmake", default=os.environ.get("CMAKE", "cmake"))
    args = ap.parse_args()
    port = os.path.abspath(args.port)
    if args.command == "stage":
        res = check_stage(workspace(port), args.output)
    elif args.command == "noop":
        res = noop(port, args.cmake, args.output)
        json.dump(res, open(os.path.join(args.output, "noop.json"), "w"), indent=1)
    else:
        res = edits(port, args.cmake, args.output)
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
