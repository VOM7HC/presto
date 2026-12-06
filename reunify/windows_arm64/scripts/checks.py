"""Windows ARM64 acceptance checks that read build outputs and inventories.

Each subcommand writes a JSON list of {"check", "pass", "detail"} records and
exits 1 when a check fails.

  stage        staged tree: required launcher, DLLs, helpers, ZIPs and
               resources; every .exe/.dll is a PE file with machine 0xAA64;
               the x64-only payloads (D3DCompiler_43.dll, win64 GStreamer
               DLLs) are absent; both ZIPs pass `7z t`
  pe-tree      every .exe/.dll under the given directories is 0xAA64 (the
               legacy workflow checks Release/ and VS_Output_ARM64/Release)
  libs         `dumpbin /headers` on every *.lib in the given directories: each
               COFF member reports "AA64 machine (ARM64)", and the CMake build
               produces the same library names as the legacy library roots
  stackswitch  the linker maps show the Win32-thread ECMAScript stack-switch
               backend (Win32Thread, from es_oppseudothread_jumbo.obj)
  inventory    the CMake snapshot's generated projects and the tracked legacy
               projects evaluate to the same Release|ARM64 items as the legacy
               worktree's, and inventory.cmake lists them in that order
  diff         classification of compare.py's legacy-vs-cmake diff
  digest       SHA-256 digest of a tree (path, size, file hash)
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# Python ignores PYTHONDONTWRITEBYTECODE under -I: keep the port-module import
# from writing __pycache__ into the checkout that verify.ps1 fingerprints.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

REQUIRED = ["opera.exe", "Opera.dll", "mapi/OperaMAPI.dll", "pluginwrapper/opera_plugin_wrapper.exe",
            "updatechecker/opera_autoupdate.exe", "skin/standard_skin.zip", "locale/en/en.zip",
            "locale/en/en.lng", "encoding.bin"]
X64_ONLY = re.compile(r"^(D3DCompiler_43\.dll|gstreamer/.*\.dll)$", re.I)


def record(results, name, ok, detail=None):
    results.append({"check": name, "pass": bool(ok), "detail": detail})
    print("[%s] %s" % ("PASS" if ok else "FAIL", name))


def finish(results, output):
    Path(output).write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    sys.exit(0 if all(r["pass"] for r in results) else 1)


def pe_machine(path):
    with open(path, "rb") as f:
        head = f.read(4096)
    if head[:2] != b"MZ":
        return None
    off = int.from_bytes(head[0x3C:0x40], "little")
    with open(path, "rb") as f:
        f.seek(off)
        sig = f.read(6)
    if sig[:4] != b"PE\0\0":
        return None
    return "0x%04X" % int.from_bytes(sig[4:6], "little")


def cmd_stage(a):
    inv = json.loads(Path(a.inventory).read_text(encoding="utf-8"))["inventory"]
    results = []
    missing = [p for p in REQUIRED if p not in inv]
    record(results, "staged launcher, DLLs, helpers, ZIPs and resources present", not missing,
           {"required": REQUIRED, "missing": missing, "files": len(inv)})
    binaries = sorted(p for p in inv if p.lower().endswith((".exe", ".dll")))
    bad = sorted(p for p in binaries if inv[p]["kind"] != "pe" or inv[p]["pe"]["machine_code"] != "0xAA64")
    other_pe = sorted(p for p, e in inv.items() if e["kind"] == "pe" and p not in binaries)
    record(results, "every staged EXE and DLL is ARM64 (PE machine 0xAA64)", binaries and not bad,
           {"exe_dll": len(binaries), "not_arm64": {p: inv[p].get("pe", {}).get("machine_code") for p in bad},
            "machines": {p: inv[p]["pe"]["machine_code"] for p in binaries}, "other_pe_files": other_pe})
    x64 = sorted(p for p in inv if X64_ONLY.match(p))
    record(results, "x64-only payloads (D3DCompiler_43.dll, win64 GStreamer DLLs) are not staged", not x64,
           {"found": x64})
    zips = {p: e for p, e in inv.items() if e["kind"] == "zip"}
    zip_ok = {p: bool(e.get("7z_test_ok") and e.get("zip_python_test")) for p, e in zips.items()}
    record(results, "skin and dictionary ZIPs pass 7z t",
           sorted(zips) == ["locale/en/en.zip", "skin/standard_skin.zip"] and all(zip_ok.values()),
           {p: {"entries": e.get("zip_entries"), "7z_exit": e.get("7z_test_exit"), "ok": zip_ok[p]} for p, e in zips.items()})
    finish(results, a.output)


def cmd_pe_tree(a):
    results = []
    for spec in a.dir:
        label, root = spec.split("=", 1)
        files = sorted(p for p in Path(root).rglob("*") if p.is_file() and p.suffix.lower() in (".exe", ".dll"))
        machines = {str(p.relative_to(root)).replace("\\", "/"): pe_machine(p) for p in files}
        bad = {k: v for k, v in machines.items() if v != "0xAA64"}
        record(results, "%s: every EXE and DLL under %s is 0xAA64" % (label, root), files and not bad,
               {"files": len(files), "not_arm64": bad, "machines": machines})
    finish(results, a.output)


def dumpbin_machines(dumpbin, lib):
    r = subprocess.run([dumpbin, "/headers", str(lib)], capture_output=True, text=True, errors="replace")
    lines = [l.strip() for l in r.stdout.splitlines() if re.search(r"machine \(", l, re.I)]
    return r.returncode, lines


def cmd_libs(a):
    results = []
    names = {}
    for spec in a.root:
        label, root = spec.split("=", 1)
        root = Path(root)
        if not root.is_dir():
            record(results, "%s library directory %s exists" % (label, root), False)
            continue
        for lib in sorted(root.glob("*.lib")):
            rc, lines = dumpbin_machines(a.dumpbin, lib)
            wrong = [l for l in lines if not re.search(r"AA64 machine \(ARM64\)", l)]
            names.setdefault(label, []).append(lib.name.lower())
            record(results, "%s %s: every COFF member is ARM64 (dumpbin /headers)" % (label, lib.name),
                   rc == 0 and lines and not wrong,
                   {"path": str(lib), "dumpbin_exit": rc, "machine_headers": len(lines),
                    "distinct": sorted(set(lines)), "wrong": wrong[:5]})
    labels = sorted(names)
    if len(labels) == 2:
        x, y = (sorted(names[l]) for l in labels)
        record(results, "CMake produces the libraries of the legacy workflow's library roots", x == y,
               {labels[0]: x, labels[1]: y})
    finish(results, a.output)


def map_symbols(path):
    hits = []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if "Win32Thread" in line or "OpPseudoThread" in line:
            parts = line.split()
            if len(parts) >= 4:
                hits.append((parts[1], parts[-1]))
    return hits


def cmd_stackswitch(a):
    results = []
    for spec in a.map:
        label, path = spec.split("=", 1)
        hits = map_symbols(path)
        win32 = sorted({s for s, obj in hits if "Win32Thread" in s and obj.lower().endswith("es_oppseudothread_jumbo.obj")})
        threaded = sorted({s for s, obj in hits if "OpPseudoThreadThreaded" in s or "OpPseudoThread" in s})
        record(results, "%s: Opera.dll links the Win32-thread stack-switch backend (Win32Thread from es_oppseudothread_jumbo.obj)" % label,
               bool(win32), {"map": path, "win32thread_symbols": win32[:20], "oppseudothread_symbols": len(threaded)})
    finish(results, a.output)


def cmd_inventory(a):
    import presto_setup as ps
    results = []
    legacy, snapshot = os.path.abspath(a.legacy_root), os.path.abspath(a.snapshot)
    detail = {}
    same = True
    for name in ps.PROJECTS:
        rel = "platforms/windows/%s.vcxproj" % name
        x, ex = ps.parse_project(os.path.join(legacy, *rel.split("/")), legacy)
        y, ey = ps.parse_project(os.path.join(snapshot, *rel.split("/")), snapshot)
        eq = x == y and ex == ey
        same &= eq
        detail[name] = {"equal": eq, "compiled": [len(x["ClCompile"]), len(y["ClCompile"])],
                        "jumbo_units": [sum("_jumbo." in r for r, _ in x["ClCompile"]), sum("_jumbo." in r for r, _ in y["ClCompile"])],
                        "resources": [len(x["ResourceCompile"]), len(y["ResourceCompile"])],
                        "masm": [len(x["MASM"]), len(y["MASM"])], "excluded": [ex, ey]}
    lx, sx = ps.static_inventory(legacy)
    ly, sy = ps.static_inventory(snapshot)
    detail["static_projects"] = {"equal": lx == ly, "legacy": sx, "cmake": sy}
    same &= lx == ly
    record(results, "Release|ARM64 items of the generated and tracked projects equal the legacy worktree's", same, detail)
    text = Path(a.inventory).read_text(encoding="utf-8")
    want = []
    for name in ps.PROJECTS:
        items, _ = ps.parse_project(os.path.join(snapshot, "platforms", "windows", name + ".vcxproj"), snapshot)
        want.append("set(PRESTO_%s_SOURCES\n%s)" % (name.upper(), ps.cmake_list(r for r, _ in items["ClCompile"])))
    want.extend(l for l in ly if "_SOURCES" in l)
    missing = [w.split("\n", 1)[0] for w in want if w not in text]
    record(results, "inventory.cmake lists every compile item in project order", not missing, {"missing_blocks": missing})
    finish(results, a.output)


def cmd_diff(a):
    d = json.loads(Path(a.diff).read_text(encoding="utf-8"))
    la, lb = d["a"], d["b"]
    results = []
    record(results, "staged paths match legacy", d["paths_equal"],
           {"files": d["files"], "only_" + la: d["only_in_" + la], "only_" + lb: d["only_in_" + lb]})
    iface = {p: r["pe"] for p, r in d["differences"].items() if r["status"] == "pe-interface-different"}
    record(results, "PE machine types, imports and named exports match legacy", not iface,
           {"status_counts": d["status_counts"], "pe_machines": d["pe_machines"],
            "interface_differences": {p: {k: v for k, v in r.items() if k in ("machine", "import_differences", "export_differences")}
                                      for p, r in iface.items()}})
    unexplained = sorted(p for p, r in d["differences"].items() if r["status"] == "different")
    record(results, "no unexplained content differences (lng timestamps, ZIP metadata and PE builds only)", not unexplained,
           {"unexplained": unexplained, "status_counts": d["status_counts"]})
    sizes = {p: r["size"] for p, r in d["differences"].items() if r["size"][0] != r["size"][1]}
    record(results, "per-file sizes match legacy", not sizes, {"size_differences": sizes,
           "same_size_files": d["same_size_files"]})
    finish(results, a.output)


def tree_digest(root):
    h = hashlib.sha256()
    files = sorted(p for p in Path(root).rglob("*") if p.is_file())
    for p in files:
        rel = p.relative_to(root).as_posix()
        data = p.read_bytes()
        h.update(("%s\0%d\0%s\n" % (rel, len(data), hashlib.sha256(data).hexdigest())).encode())
    return {"tree": str(root), "files": len(files), "digest": h.hexdigest()}


def cmd_digest(a):
    r = tree_digest(a.tree)
    Path(a.output).write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
    print("%s: %d files, sha256 %s" % (r["tree"], r["files"], r["digest"]))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("stage"); s.add_argument("--inventory", required=True); s.add_argument("--output", required=True)
    s = sub.add_parser("pe-tree"); s.add_argument("--dir", action="append", required=True); s.add_argument("--output", required=True)
    s = sub.add_parser("libs"); s.add_argument("--dumpbin", required=True); s.add_argument("--root", action="append", required=True)
    s.add_argument("--output", required=True)
    s = sub.add_parser("stackswitch"); s.add_argument("--map", action="append", required=True); s.add_argument("--output", required=True)
    s = sub.add_parser("inventory"); s.add_argument("--legacy-root", required=True); s.add_argument("--snapshot", required=True)
    s.add_argument("--inventory", required=True); s.add_argument("--output", required=True)
    s = sub.add_parser("diff"); s.add_argument("--diff", required=True); s.add_argument("--output", required=True)
    s = sub.add_parser("digest"); s.add_argument("--tree", required=True); s.add_argument("--output", required=True)
    a = p.parse_args()
    {"stage": cmd_stage, "pe-tree": cmd_pe_tree, "libs": cmd_libs, "stackswitch": cmd_stackswitch,
     "inventory": cmd_inventory, "diff": cmd_diff, "digest": cmd_digest}[a.cmd](a)


if __name__ == "__main__":
    main()
