"""Compare the Xcode build commands of the legacy and CMake builds.

Reads both xcodebuild logs and extracts every CompileC, ProcessPCH(++), Ld,
Strip, SetMode, SetOwnerAndGroup, ProcessInfoPlistFile, CpResource, SymLink and
PhaseScriptExecution-free task with its command line. Response files
(``@...-common-args.resp``) are expanded from the build trees. Workspace roots,
products directories, per-target intermediate directories and the hashed
precompiled-header directories and the path hashes Xcode appends to objects of
same-named sources are replaced with placeholders. Commands are
matched by task and normalized path (source file, PCH and language, output)
and compared token by token. The ARM64 JPEG encoder's single CMake-only
-fno-vectorize flag is reported separately. Exits 1 for any other difference or a task
exists on one side only, except Xcode's eager-linking text stubs of the
framework in the build tree (GenerateTAPI and its SymLink), which are listed
but belong to no product.

The working directory of each command (``cd``) is reported separately: the
legacy project directory is platforms/mac, the CMake project's is
reunify/mac_arm64/product; no compared command uses a relative path.
"""

import argparse
import json
import os
import re
import shlex
import sys

TASKS = ("GenerateTAPI", "CompileC", "ProcessPCH", "ProcessPCH++", "Ld", "Strip", "SetMode", "SetOwnerAndGroup",
         "ProcessInfoPlistFile", "CpResource", "SymLink", "MkDir", "Touch", "CopyPlistFile",
         "ProcessProductPackaging", "RegisterExecutionPolicyException", "Validate", "Libtool")


def parse_log(path):
    tasks = []
    cur = None
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.rstrip("\n")
        if not line.startswith(" "):
            if cur:
                tasks.append(cur)
                cur = None
            head = line.split(" ", 1)[0]
            if head in TASKS and "(in target '" in line:
                target = re.search(r"\(in target '([^']+)'", line).group(1)
                cur = {"task": head, "header": line, "target": target, "lines": []}
            continue
        if cur is not None:
            cur["lines"].append(line.strip())
    if cur:
        tasks.append(cur)
    for t in tasks:
        cmd_lines = [l for l in t["lines"] if l and not l.startswith(("cd ", "export ", "Using response file"))]
        t["cwd"] = next((l[3:] for l in t["lines"] if l.startswith("cd ")), None)
        t["command"] = cmd_lines[-1] if cmd_lines else ""
    return tasks


class Normalizer:
    def __init__(self, pairs, tmp_patterns):
        self.pairs = sorted(pairs, key=lambda p: -len(p[0]))
        self.tmp = tmp_patterns

    def __call__(self, s):
        for pat, rep in self.tmp:
            s = re.sub(pat, rep, s)
        for old, new in self.pairs:
            s = s.replace(old, new)
        s = re.sub(r"SharedPrecompiledHeaders/SharedPrecompiledHeaders/\d+/", "SharedPrecompiledHeaders/<H>/", s)
        # Xcode suffixes objects of sources sharing a base name with a hash of
        # the source path: -<32 hex digits>.o/.d/.dia
        s = re.sub(r"-[0-9a-f]{32}\.(o|d|dia)$", r"-<PATHHASH>.\1", s)
        return s


def tokens(cmd, norm):
    try:
        words = shlex.split(cmd)
    except ValueError:
        words = cmd.split()
    out = []
    for w in words:
        if w.startswith("@") and w.endswith(".resp"):
            # Missing response files leave the effective flags unknown.
            with open(w[1:], encoding="utf-8") as response:
                out.extend(norm(x) for x in shlex.split(response.read()))
        else:
            out.append(norm(w))
    return out


def key(task, norm):
    """Task, target and normalized subject. Framework-component sources are
    compiled by both OperaFramework and PluginWrapper64, so the target is
    part of the key."""
    h = norm(task["header"])
    h = h.split(" (in target")[0]
    parts = h.split()
    if task["task"] == "CompileC":
        return ("CompileC", task["target"], parts[2], parts[5] if len(parts) > 5 else "")
    if task["task"].startswith("ProcessPCH"):
        return (task["task"], task["target"], parts[2], parts[5] if len(parts) > 5 else "")
    return (task["task"], task["target"], " ".join(parts[1:]))


def encoder_exception(task_key, legacy, cmake, legacy_header, cmake_header):
    # Apple Clang varies the SIMD reduction in JayJFIFEncoder::getHuffmanCode.
    source = "<ROOT>/modules/jaypeg/src/encoder/jayjfifencoder.cpp"
    if task_key != ("CompileC", "OperaFramework", source, "c++"):
        return False
    if any(h.split()[3:6] != ["normal", "arm64", "c++"] for h in (legacy_header, cmake_header)):
        return False
    if ("-c", source) not in zip(cmake, cmake[1:]):
        return False
    flag = "-fno-vectorize"
    return cmake.count(flag) == 1 and [arg for arg in cmake if arg != flag] == legacy


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--legacy-log", required=True)
    ap.add_argument("--legacy-root", required=True)
    ap.add_argument("--cmake-log", required=True)
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--workspace-build", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    lroot = os.path.realpath(args.legacy_root)
    snap = os.path.realpath(args.snapshot)
    build = os.path.realpath(args.workspace_build)
    port = os.path.dirname(os.path.dirname(build))
    port = os.path.dirname(port)
    lnorm = Normalizer([(lroot + "/output/Release", "<PRODUCTS>"), (lroot + "/build", "<OBJROOT>"),
                        (lroot + "/platforms/mac/../media_backends/libvpx/build/opera/unix/tmp", "<VPX>"),
                        (lroot, "<ROOT>")],
                       [(re.escape(lroot) + r"/build/Opera\.build/Release/([A-Za-z0-9]+)\.build", r"<TMP:\1>")])
    cnorm = Normalizer([(build + "/products/Release", "<PRODUCTS>"), (build + "/product/build", "<OBJROOT>"),
                        (build + "/libvpx", "<VPX>"), (snap, "<ROOT>")],
                       [(re.escape(build) + r"/product/build/([A-Za-z0-9]+)\.build/Release", r"<TMP:\1>")])
    L, C = parse_log(args.legacy_log), parse_log(args.cmake_log)
    lt = {key(t, lnorm): t for t in L}   # last occurrence wins (the legacy framework links twice)
    ct = {key(t, cnorm): t for t in C}
    report = {"compared": 0, "identical": 0, "by_task": {}, "differences": [], "only_legacy": [], "only_cmake": [],
              "cwd": {"legacy": sorted({t["cwd"] for t in L if t["cwd"]}),
                      "cmake": sorted({t["cwd"] for t in C if t["cwd"]})}}
    report["intermediate_only"] = []
    report["allowed_differences"] = []
    for k in sorted(set(lt) | set(ct), key=str):
        if (k not in ct or k not in lt) and "<OBJROOT>/EagerLinkingTBDs/" in k[-1]:
            # Xcode's eager-linking text stub of the framework, in the build
            # tree only; no product contains it.
            report["intermediate_only"].append(("legacy: " if k in lt else "cmake: ") + " ".join(k))
            continue
        if k not in ct:
            report["only_legacy"].append(" ".join(k))
            continue
        if k not in lt:
            report["only_cmake"].append(" ".join(k))
            continue
        a, b = tokens(lt[k]["command"], lnorm), tokens(ct[k]["command"], cnorm)
        report["compared"] += 1
        bt = report["by_task"].setdefault(k[0], {"compared": 0, "identical": 0})
        bt["compared"] += 1
        if a == b:
            report["identical"] += 1
            bt["identical"] += 1
        elif encoder_exception(k, a, b, lt[k]["header"], ct[k]["header"]):
            report["allowed_differences"].append({"task": " ".join(k), "cmake_only": ["-fno-vectorize"]})
        else:
            sa, sb = set(a), set(b)
            report["differences"].append({"task": " ".join(k), "legacy_only": [x for x in a if x not in sb],
                                          "cmake_only": [x for x in b if x not in sa],
                                          "order_only": sa == sb and len(a) == len(b)})
    json.dump(report, open(args.output, "w"), indent=1)
    print("compared %d commands, %d identical after normalization" % (report["compared"], report["identical"]))
    for task, c in sorted(report["by_task"].items()):
        print("  %-36s %5d compared, %5d identical" % (task, c["compared"], c["identical"]))
    for d in report["allowed_differences"]:
        print("ALLOWED %s cmake-only %s" % (d["task"], d["cmake_only"]))
    for d in report["differences"][:30]:
        print("DIFF %s\n  legacy-only %s\n  cmake-only  %s" % (d["task"], d["legacy_only"][:12], d["cmake_only"][:12]))
    for x in report["intermediate_only"]:
        print("INTERMEDIATE-ONLY (eager-linking stub, not in any product) " + x)
    for x in report["only_legacy"][:20]:
        print("ONLY-LEGACY " + x)
    for x in report["only_cmake"][:20]:
        print("ONLY-CMAKE " + x)
    compiled = report["by_task"].get("CompileC", {}).get("compared", 0)
    if not compiled:
        print("No matching CompileC commands found")
    ok = compiled > 0 and not report["differences"] and not report["only_legacy"] and not report["only_cmake"]
    print("verdict: %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
