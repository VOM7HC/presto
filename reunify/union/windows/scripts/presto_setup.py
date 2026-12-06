"""Private source snapshot, legacy source generation and source inventory for
the Windows CMake graphs.

Subcommands
  configure    Sync the snapshot, run the legacy generators in it and write the
               CMake source inventory. Called by CMake at configure time.
  build-check  Sync the snapshot at build time. Re-run the generators when a
               generator input changed or a recorded generated file is missing.
               Fails if the regenerated inventory differs from the configured
               one, so the next build reconfigures.

The canonical checkout is only read. Every write goes to the snapshot
(``--snapshot``) or the state directory (``--state``) inside the build tree.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

# Top-level paths in the checkout that are not product inputs.
EXCLUDED_PREFIXES = ("reunify/", ".github/", "document/")

# Changes to these files never require the source generators to re-run: the
# generators read manifests, configuration headers, string databases and
# definitions, not translation units. Anything else that changes in the
# snapshot triggers a (content-preserving) regeneration.
NON_GENERATOR_INPUT_SUFFIXES = (".cpp", ".c", ".cc", ".cxx", ".asm", ".rc", ".rci", ".ico", ".bmp", ".png", ".cur")

# Both Windows workflows run these commands from the snapshot root.
GENERATORS = [
    ("operasetup", ["modules/hardcore/scripts/operasetup.py", "-DMSWIN=1", "-DFEATURE_SELFTEST=NO", "-DSYSTEM_64BIT=YES",
                    "--platform_product_config=platforms/windows/config.h", "--makelang_db=data/strings/english.db",
                    "--makelang_db=adjunct/quick/english_local.db", "--makelang_opt=-E",
                    "--mainline_configuration=current", "-I.", "--generate_pch"], (0,)),
    ("hardcoded-search", ["adjunct/desktop_util/search/generate_hardcoded_searches.py"], (0,)),
    ("sourcessetup", ["modules/hardcore/scripts/sourcessetup.py", "--ignore-missing-sources"], (0, 2)),
    ("vcxproj-update", ["platforms/windows/vcxproj_update.py"], (0,)),
]
REQUIRED_OUTPUTS = ("core/pch.h", "adjunct/desktop_util/search/hardcoded_searches.inl",
                    "platforms/windows/Opera.vcxproj", "platforms/windows/plugin_wrapper.vcxproj",
                    "platforms/windows/OperaMAPI.vcxproj")

# Generated Visual Studio projects whose compile items become CMake targets.
PROJECTS = ("Opera", "plugin_wrapper", "OperaMAPI")

# Tracked legacy projects whose Release items become CMake targets.
# (CMake prefix, project path)
STATIC_PROJECTS = (
    ("DESKTOP_STARTER", "platforms/windows/desktop_starter/desktop_starter.vcxproj"),
    ("LIBVPX", "platforms/media_backends/libvpx/build/opera/msvc2010/libvpx.vcxproj"),
    ("AUTOUPDATE_CHECKER", "adjunct/autoupdate/autoupdate_checker/autoupdate_checker_vc2010.vcxproj"),
    ("TINYXML", "adjunct/autoupdate/autoupdate_checker/platforms/universal_adaptation_layer/tinyxml/tinyxml_lib.vcxproj"),
)
SOLUTION = "platforms/windows/Opera_vc2010.sln"

# Release configurations for both solution platforms. Only x64 builds the two
# libvpx assembly helpers.
EXPECTED_CONFIG = {
    "desktop_starter": "Release", "Opera": "Release", "OperaProjectFile": "Jumbo",
    "operasetup": "Release", "BuildResources": "Release", "IDL_files": "Release",
    "plugin_wrapper": "Release", "OperaMAPI": "Release", "libvpx": "Release",
    "libvpx_asm_offsets": "Release", "libvpx_int_extract": "Release",
    "autoupdate_checker": "Release", "tinyxml": "Release",
}

# Canonical files whose change must re-run CMake (they change the inventory).
def is_inventory_input(rel):
    base = rel.rsplit("/", 1)[-1]
    if base.startswith("module.") or base == "readme.txt" and rel.count("/") == 1:
        return True
    if rel == SOLUTION or any(rel == path for _, path in STATIC_PROJECTS):
        return True
    if rel.startswith("platforms/windows/") and rel.count("/") == 2 and (
            base.endswith(".vcxproj.template") or base.endswith(".vcxproj.filters.template")
            or base in ("vcxproj_update.py", "optimize_speed.txt")):
        return True
    return rel.startswith("modules/hardcore/scripts/") and base.endswith(".py")


def log(msg):
    print("[presto-setup] " + msg, flush=True)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def write_if_changed(path, text):
    try:
        with open(path, encoding="utf-8", newline="") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return True


def tracked_files(canonical):
    out = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-z"], cwd=canonical,
                         check=True, capture_output=True).stdout
    files = [p.decode("utf-8") for p in out.split(b"\0") if p]
    return [p for p in files if not p.startswith(EXCLUDED_PREFIXES)]


def stat_key(path):
    st = os.stat(path)
    return [st.st_size, st.st_mtime_ns]


# --------------------------------------------------------------------------
# Snapshot

def sync(canonical, snapshot, state_dir):
    """Mirror the canonical tracked files into the snapshot. Only files whose
    canonical or snapshot copy changed since the last sync are copied, with
    their timestamps, so MSBuild sees exactly the edited inputs as changed."""
    t0 = time.time()
    record_path = os.path.join(state_dir, "snapshot-files.json")
    record = load_json(record_path, {})
    files = tracked_files(canonical)
    current = set(files)
    changed, missing = [], []
    new_record = {}
    for rel in files:
        src = os.path.join(canonical, rel)
        dst = os.path.join(snapshot, rel)
        try:
            src_key = stat_key(src)
        except FileNotFoundError:
            missing.append(rel)   # deleted in the working tree but still tracked
            continue
        old = record.get(rel)
        dst_key = None
        if old is not None:
            try:
                dst_key = stat_key(dst)
            except FileNotFoundError:
                pass
        if old is None or old[0] != src_key or dst_key != old[1]:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.lexists(dst):
                os.chmod(dst, 0o666)
            shutil.copy2(src, dst)
            dst_key = stat_key(dst)
            changed.append(rel)
        new_record[rel] = [src_key, dst_key]
    removed = []
    for rel in record:
        if rel not in current or rel in missing:
            dst = os.path.join(snapshot, rel)
            if os.path.lexists(dst):
                os.chmod(dst, 0o666)
                os.remove(dst)
            removed.append(rel)
    save_json(record_path, new_record)
    if changed or removed:
        log("snapshot: %d file(s) copied, %d removed, %d tracked (%.1fs)"
            % (len(changed), len(removed), len(new_record), time.time() - t0))
    return files, changed + removed


def snapshot_identity(canonical, files):
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=canonical, capture_output=True, text=True).stdout.strip()
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "--", "."] +
                            [":(exclude)" + p.rstrip("/") for p in EXCLUDED_PREFIXES],
                            cwd=canonical, capture_output=True, text=True).stdout
    return {"head": head, "tracked_files": len(files), "tracked_modifications": status.splitlines()}


# --------------------------------------------------------------------------
# Generation

def scan_untracked(snapshot, tracked):
    result = {}
    for root, dirs, names in os.walk(snapshot):
        # os.walk descends into junctions on Windows; stay inside the snapshot.
        dirs[:] = [d for d in dirs if not os.path.isjunction(os.path.join(root, d))]
        for name in names:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, snapshot).replace(os.sep, "/")
            if rel not in tracked:
                try:
                    result[rel] = stat_key(full)
                except FileNotFoundError:
                    pass
    return result


def purge_untracked(snapshot, tracked):
    removed = 0
    for rel in scan_untracked(snapshot, tracked):
        full = os.path.join(snapshot, rel)
        os.chmod(full, 0o666)
        os.remove(full)
        removed += 1
    if removed:
        log("removed %d untracked file(s) from the snapshot before a clean generation" % removed)


def run_generators(python, snapshot, state_dir):
    logs = os.path.join(state_dir, "logs")
    os.makedirs(logs, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    results = []
    for name, argv, ok in GENERATORS:
        t0 = time.time()
        with open(os.path.join(logs, name + ".log"), "w", encoding="utf-8", errors="replace") as out:
            rc = subprocess.run([python] + argv, cwd=snapshot, stdout=out, stderr=subprocess.STDOUT, env=env).returncode
        results.append({"step": name, "command": " ".join(["python"] + argv), "exit": rc,
                        "seconds": round(time.time() - t0, 1)})
        if rc not in ok:
            raise SystemExit("%s failed with exit code %d (see %s)" % (name, rc, os.path.join(logs, name + ".log")))
    for rel in REQUIRED_OUTPUTS:
        if not os.path.isfile(os.path.join(snapshot, rel)):
            raise SystemExit("generation did not produce %s" % rel)
    return results


def generate(python, snapshot, state_dir, tracked):
    """Run the generators and update the record of generated files: every file
    a run creates or rewrites, plus previously recorded files that still exist."""
    tracked = set(tracked)
    gen_path = os.path.join(state_dir, "generated-files.txt")
    if os.path.isfile(gen_path):
        with open(gen_path, encoding="utf-8") as f:
            previous = [line.strip() for line in f if line.strip()]
    else:
        purge_untracked(snapshot, tracked)
        previous = []
    before = scan_untracked(snapshot, tracked)
    t0 = time.time()
    steps = run_generators(python, snapshot, state_dir)
    after = scan_untracked(snapshot, tracked)
    written = sorted(rel for rel, key in after.items() if before.get(rel) != key)
    generated = sorted((set(p for p in previous if p in after)) | set(written))
    write_if_changed(gen_path, "".join(p + "\n" for p in generated))
    log("generators ran in %.1fs: %d file(s) written, %d generated file(s) recorded"
        % (time.time() - t0, len(written), len(generated)))
    save_json(os.path.join(state_dir, "generation.json"),
              {"steps": steps, "written": len(written), "generated": len(generated), "written_files": written})
    return generated, written


# --------------------------------------------------------------------------
# Inventory

NS = "{http://schemas.microsoft.com/developer/msbuild/2003}"


def condition_true(cond, platform):
    if not cond:
        return True
    expr = cond.replace("$(Configuration)", "Release").replace("$(Platform)", platform)
    parts = [p.strip() for p in expr.split(" and ")]
    for part in parts:
        part = part.strip("() ")
        for op in ("==", "!="):
            if op in part:
                a, b = (s.strip().strip("'") for s in part.split(op, 1))
                if (a.lower() == b.lower()) != (op == "=="):
                    return False
                break
        else:
            raise SystemExit("unsupported MSBuild condition in generated project: %r" % cond)
    return True


def item_metadata(item, platform):
    meta = {}
    for m in item:
        if condition_true(m.get("Condition"), platform):
            meta[m.tag.replace(NS, "")] = (m.text or "").strip()
    return meta


def parse_project(path, snapshot, platform):
    """Return the Release compile, resource and assembler items of a
    project in document order, with their per-file settings."""
    project_dir = os.path.dirname(path)
    root = ET.parse(path).getroot()
    items = {"ClCompile": [], "ResourceCompile": [], "MASM": [], "YASM": []}
    excluded = 0
    for group in root.iter(NS + "ItemGroup"):
        if not condition_true(group.get("Condition"), platform):
            continue
        for item in group:
            kind = item.tag.replace(NS, "")
            if kind not in items or not condition_true(item.get("Condition"), platform):
                continue
            meta = item_metadata(item, platform)
            full = os.path.normpath(os.path.join(project_dir, item.get("Include")))
            rel = os.path.relpath(full, snapshot).replace(os.sep, "/")
            if rel.startswith("../"):
                raise SystemExit("%s references %s outside the snapshot" % (path, item.get("Include")))
            if meta.get("ExcludedFromBuild", "").lower() == "true":
                excluded += 1
                continue
            setting = {}
            if kind == "ClCompile":
                pch = meta.get("PrecompiledHeader")
                if pch == "Create":
                    setting["pch"] = "create"
                elif pch == "":
                    setting["pch"] = "none"
                elif meta.get("PrecompiledHeaderFile", "core/pch.h") != "core/pch.h":
                    setting["pch"] = "use:" + meta["PrecompiledHeaderFile"]
                defs = meta.get("PreprocessorDefinitions")
                if defs:
                    setting["defines"] = [d for d in defs.split(";") if d and d != "%(PreprocessorDefinitions)"]
                opt = meta.get("Optimization")
                if opt:
                    if opt != "MaxSpeed":
                        raise SystemExit("unexpected per-file optimization %s for %s" % (opt, rel))
                    setting["optimize"] = "speed"
                unknown = set(meta) - {"PrecompiledHeader", "PrecompiledHeaderFile", "PreprocessorDefinitions",
                                       "Optimization", "ExcludedFromBuild"}
                if unknown:
                    raise SystemExit("unhandled per-file settings %s for %s" % (sorted(unknown), rel))
            elif meta:
                raise SystemExit("unhandled %s settings %s for %s" % (kind, meta, rel))
            items[kind].append((rel, setting))
    return items, excluded


def cmake_list(values):
    return "\n".join('  "%s"' % v for v in values)


def write_inventory(snapshot, state_dir, generated, platform):
    generated = set(generated)
    projects = {}
    settings = {}
    for name in PROJECTS:
        items, excluded = parse_project(os.path.join(snapshot, "platforms", "windows", name + ".vcxproj"), snapshot, platform)
        if items["YASM"] or items["MASM"] and (platform != "x64" or name != "plugin_wrapper"):
            raise SystemExit(f"Unsupported assembler items in {name} for Release|{platform}")
        projects[name] = (items, excluded)
        for rel, setting in items["ClCompile"]:
            prev = settings.setdefault(rel, setting)
            if prev != setting:
                raise SystemExit("%s has different per-file settings in two projects: %s / %s" % (rel, prev, setting))
    lines = ["# Generated from Windows projects for Release|" + platform + ". Do not edit.", ""]
    summary = {}
    for name, (items, excluded) in projects.items():
        key = name.upper()
        srcs = [rel for rel, _ in items["ClCompile"]]
        lines.append("set(PRESTO_%s_SOURCES\n%s)" % (key, cmake_list(srcs)))
        lines.append("set(PRESTO_%s_RESOURCES\n%s)" % (key, cmake_list(r for r, _ in items["ResourceCompile"])))
        lines.append("set(PRESTO_%s_MASM\n%s)" % (key, cmake_list(r for r, _ in items["MASM"])))
        lines.append("set(PRESTO_%s_EXCLUDED_COUNT %d)" % (key, excluded))
        summary[name] = {"compiled": len(srcs), "jumbo_units": sum(1 for s in srcs if "_jumbo." in s),
                         "excluded": excluded, "resources": len(items["ResourceCompile"]),
                         "masm": len(items["MASM"]), "yasm": len(items["YASM"]),
                         "generated_compiled": sum(1 for s in srcs if s in generated)}
    groups = {"create": [], "none": [], "jumbo": [], "speed": [], "allow_system_includes": []}
    for rel, s in sorted(settings.items()):
        pch = s.get("pch")
        if pch == "create":
            groups["create"].append(rel)
        elif pch == "none":
            groups["none"].append(rel)
        elif pch == "use:core/pch_jumbo.h":
            groups["jumbo"].append(rel)
        elif pch is not None:
            raise SystemExit("unexpected precompiled header %s for %s" % (pch, rel))
        if s.get("optimize") == "speed":
            groups["speed"].append(rel)
        defs = s.get("defines", [])
        if defs == ["ALLOW_SYSTEM_INCLUDES"]:
            groups["allow_system_includes"].append(rel)
        elif defs:
            raise SystemExit("unexpected per-file definitions %s for %s" % (defs, rel))
    lines.append("set(PRESTO_PCH_CREATE_SOURCES\n%s)" % cmake_list(groups["create"]))
    lines.append("set(PRESTO_PCH_NONE_SOURCES\n%s)" % cmake_list(groups["none"]))
    lines.append("set(PRESTO_PCH_JUMBO_SOURCES\n%s)" % cmake_list(groups["jumbo"]))
    lines.append("set(PRESTO_OPTIMIZE_SPEED_SOURCES\n%s)" % cmake_list(groups["speed"]))
    lines.append("set(PRESTO_ALLOW_SYSTEM_INCLUDES_SOURCES\n%s)" % cmake_list(groups["allow_system_includes"]))
    compiled = sorted(rel for rel in settings if rel in generated)
    lines.append("set(PRESTO_GENERATED_COMPILED_SOURCES\n%s)" % cmake_list(compiled))
    static, static_summary = static_inventory(snapshot, platform)
    lines.extend(static)
    summary["static_projects"] = static_summary
    solution = solution_build(snapshot, platform)
    summary["solution"] = solution
    text = "\n".join(lines) + "\n"
    changed = write_if_changed(os.path.join(state_dir, "inventory.cmake"), text)
    summary["per_file"] = {k: len(v) for k, v in groups.items()}
    summary["generated_compiled_sources"] = len(compiled)
    save_json(os.path.join(state_dir, "inventory-summary.json"), summary)
    return hashlib.sha256(text.encode("utf-8")).hexdigest(), changed


def static_inventory(snapshot, platform):
    """Compile and resource items of the tracked (not generated) legacy projects,
    in project order, evaluated for the selected platform."""
    lines, summary = [], {}
    for key, rel_path in STATIC_PROJECTS:
        items, excluded = parse_project(os.path.join(snapshot, *rel_path.split("/")), snapshot, platform)
        for kind in ("MASM", "YASM"):
            if items[kind] and (platform != "x64" or (key, kind) not in {("DESKTOP_STARTER", "MASM"), ("LIBVPX", "YASM")}):
                raise SystemExit("%s has unhandled %s items for Release|%s" % (rel_path, kind, platform))
            if items[kind]:
                lines.append("set(PRESTO_%s_%s\n%s)" % (key, kind, cmake_list(r for r, _ in items[kind])))
        pch_create = []
        for rel, setting in items["ClCompile"]:
            if setting.get("pch") == "create":
                pch_create.append(rel)
            if setting.get("defines") or setting.get("optimize") or setting.get("pch") not in (None, "create"):
                raise SystemExit("unhandled per-file settings %s for %s in %s" % (setting, rel, rel_path))
        srcs = [rel for rel, _ in items["ClCompile"]]
        lines.append("set(PRESTO_%s_SOURCES\n%s)" % (key, cmake_list(srcs)))
        lines.append("set(PRESTO_%s_RESOURCES\n%s)" % (key, cmake_list(r for r, _ in items["ResourceCompile"])))
        lines.append("set(PRESTO_%s_PCH_CREATE\n%s)" % (key, cmake_list(pch_create)))
        summary[key] = {"project": rel_path, "compiled": len(srcs), "excluded": excluded,
                        "resources": len(items["ResourceCompile"]), "pch_create": pch_create}
    return lines, summary


def solution_build(snapshot, platform):
    """Projects of the legacy solution and the configuration each builds for
    Release; fails when it differs from what the port implements."""
    config = "Release|" + platform
    expected = {name: flavor + "|" + platform for name, flavor in EXPECTED_CONFIG.items()}
    if platform == "ARM64":
        expected.update(libvpx_asm_offsets=None, libvpx_int_extract=None)
    with open(os.path.join(snapshot, *SOLUTION.split("/")), encoding="utf-8-sig") as f:
        text = f.read()
    projects = re.findall(r'Project\("\{[^}]+\}"\) = "([^"]+)", "([^"]+)", "\{([^}]+)\}"', text)
    result = {}
    for name, path, guid in projects:
        build = re.search(r"\{%s\}\.%s\.Build\.0 = (\S+)" % (guid, re.escape(config)), text, re.I)
        active = re.search(r"\{%s\}\.%s\.ActiveCfg = (\S+)" % (guid, re.escape(config)), text, re.I)
        result[name] = {"path": path.replace("\\", "/"), "active": active and active.group(1),
                        "build": build and build.group(1)}
    got = {n: v["build"] for n, v in result.items()}
    if got != expected:
        raise SystemExit("%s maps %s differently from the CMake port: %s" % (SOLUTION, config, json.dumps(
            {n: [expected.get(n), got.get(n)] for n in sorted(set(got) | set(expected))
             if expected.get(n) != got.get(n)})))
    return result


def load_inventory_generated(state_dir):
    """Generated files that a target compiles, from the last written inventory."""
    with open(os.path.join(state_dir, "inventory.cmake"), encoding="utf-8") as f:
        text = f.read()
    block = text.split("set(PRESTO_GENERATED_COMPILED_SOURCES", 1)[1].split(")", 1)[0]
    return [line.strip().strip('"') for line in block.splitlines() if line.strip().strip('"')]


def write_configure_inputs(canonical, files, state_dir):
    inputs = sorted(rel for rel in files if is_inventory_input(rel))
    text = "set(PRESTO_INVENTORY_INPUTS\n%s)\n" % cmake_list(canonical.replace("\\", "/") + "/" + r for r in inputs)
    write_if_changed(os.path.join(state_dir, "inventory-inputs.cmake"), text)


# --------------------------------------------------------------------------

def cmd_configure(args):
    os.makedirs(args.state, exist_ok=True)
    os.makedirs(args.snapshot, exist_ok=True)
    files, changed = sync(args.canonical, args.snapshot, args.state)
    generated, _ = generate(args.python, args.snapshot, args.state, files)
    digest, _ = write_inventory(args.snapshot, args.state, generated, args.platform)
    write_configure_inputs(args.canonical, files, args.state)
    state = load_json(os.path.join(args.state, "state.json"), {})
    state.update({"configured_inventory": digest, "snapshot": snapshot_identity(args.canonical, files)})
    save_json(os.path.join(args.state, "state.json"), state)
    touch(os.path.join(args.state, "inputs.stamp"))


def cmd_sync(args):
    """Only mirror the tracked product files (used to prepare a same-path legacy build)."""
    os.makedirs(args.state, exist_ok=True)
    os.makedirs(args.snapshot, exist_ok=True)
    sync(args.canonical, args.snapshot, args.state)


def cmd_build_check(args):
    t0 = time.time()
    files, changed = sync(args.canonical, args.snapshot, args.state)
    gen_path = os.path.join(args.state, "generated-files.txt")
    with open(gen_path, encoding="utf-8") as f:
        recorded = [line.strip() for line in f if line.strip()]
    missing = [p for p in recorded if not os.path.isfile(os.path.join(args.snapshot, p))]
    gen_inputs = [p for p in changed if not p.lower().endswith(NON_GENERATOR_INPUT_SUFFIXES)]
    if missing:
        log("%d generated file(s) missing, e.g. %s" % (len(missing), missing[0]))
    if gen_inputs:
        log("generator input(s) changed, e.g. %s" % gen_inputs[0])
    written = []
    if missing or gen_inputs:
        generated, written = generate(args.python, args.snapshot, args.state, files)
        still = [p for p in missing if not os.path.isfile(os.path.join(args.snapshot, p))]
        digest, _ = write_inventory(args.snapshot, args.state, generated, args.platform)
        compiled = set(load_inventory_generated(args.state))
        lost_inputs = [p for p in still if p in compiled]
        if lost_inputs:
            raise SystemExit("generation did not recreate the compile input %s" % lost_inputs[0])
        if still:
            # Side outputs that the generators only write when something
            # changed (e.g. the operasetup.h timestamp header, which no source
            # includes). They are no longer recorded as generated files.
            log("not recreated by the generators (written only on change): %s" % ", ".join(still))
        configured = load_json(os.path.join(args.state, "state.json"), {}).get("configured_inventory")
        if digest != configured:
            raise SystemExit("The source inventory changed during the build. CMake reconfigures on the next "
                             "build; run the build again.")
    if changed or written:
        touch(os.path.join(args.state, "inputs.stamp"))
    log("build check done in %.1fs (%d snapshot change(s), %d generated file(s) written)"
        % (time.time() - t0, len(changed), len(written)))


def touch(path):
    with open(path, "a"):
        pass
    os.utime(path, None)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["configure", "build-check", "sync"])
    p.add_argument("--platform", required=True, choices=["x64", "ARM64"])
    p.add_argument("--canonical", required=True)
    p.add_argument("--snapshot", required=True)
    p.add_argument("--state", required=True)
    p.add_argument("--python", default=sys.executable)
    args = p.parse_args()
    args.canonical = os.path.abspath(args.canonical)
    args.snapshot = os.path.abspath(args.snapshot)
    args.state = os.path.abspath(args.state)
    if os.path.commonpath([args.canonical, args.snapshot]) == args.canonical and \
            not os.path.relpath(args.snapshot, args.canonical).replace(os.sep, "/").startswith("reunify/"):
        raise SystemExit("the snapshot must live outside the canonical product tree")
    {"configure": cmd_configure, "build-check": cmd_build_check, "sync": cmd_sync}[args.command](args)


if __name__ == "__main__":
    main()
