"""Checks the push trigger of .github/workflows/macos-arm64-cmake.yml.

Parses the workflow YAML, then evaluates its branch and path filters the way
GitHub does (patterns in order, the last matching pattern decides, `*` stops
at `/`, `**` crosses it, `**/` also matches no directory) for one-file changes
of each kind, and checks that the paths it covers are exactly the files the
CMake configure step mirrors. GitHub only filters the first 300 changed files
of a push; use workflow_dispatch for larger pushes.

  python -I reunify/mac_arm64/scripts/test_workflow_trigger.py [--output result.json]
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github/workflows/macos-arm64-cmake.yml"
LEGACY = ROOT / ".github/workflows/macos-arm64.yml"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from presto_setup import EXCLUDED_PREFIXES  # noqa: E402

CASES = [
    ("port-only change", "reunify/mac_arm64/cmake/products.cmake", True),
    ("port script change", "reunify/mac_arm64/scripts/presto_setup.py", True),
    ("port Resources plist change", "reunify/mac_arm64/product/Resources/Info.plist", True),
    ("workflow change", ".github/workflows/macos-arm64-cmake.yml", True),
    ("legacy workflow change (its plist here-documents are inputs)", ".github/workflows/macos-arm64.yml", True),
    ("shared C++ source change", "modules/dom/src/domcore/element.cpp", True),
    ("Mac source change", "platforms/mac/pi/MacOpFont.mm", True),
    ("libvpx build input change", "platforms/media_backends/libvpx/build/opera/unix/Makefile", True),
    ("source manifest change", "platforms/mac/module.sources", True),
    ("generator change", "modules/hardcore/scripts/operasetup.py", True),
    ("Mac project generator change", "platforms/mac/scripts/buildproject.py", True),
    ("Mac project skeleton change", "platforms/mac/scripts/project-skeleton.txt", True),
    ("xcconfig change", "platforms/mac/xcodeconfigs/OperaFramework.xcconfig", True),
    ("resource staging change", "platforms/mac/scripts/buildresources.pl", True),
    ("resource manifest change", "adjunct/resources/package.xml", True),
    ("Cocoa/Growl notifier source change", "platforms/mac/pi/MacOpNotifier.mm", True),
    ("Growl archive change (mirrored, though arm64 stages no Growl)", "platforms/mac/notifications/Growl.framework.zip", True),
    ("top-level file change", "README.md", True),
    ("other port change", "reunify/linux_x64/CMakeLists.txt", False),
    ("macOS x64 port change", "reunify/mac_x64/CMakeLists.txt", False),
    ("reunify shared file change", "reunify/.gitignore", False),
    ("documentation change", "document/macos-arm64.md", False),
    ("other workflow change", ".github/workflows/linux-x64.yml", False),
    ("macOS x64 CMake workflow change", ".github/workflows/macos-x64-cmake.yml", False),
    ("macOS x64 legacy workflow change", ".github/workflows/macos-x64.yml", False),
]
BRANCH_CASES = [("master", True), ("codex/presto-reunify", True), ("feature/x", False)]


def glob_regex(pattern):
    if any(c in pattern for c in "?+[]"):
        raise ValueError("pattern uses filter syntax this check does not model: %r" % pattern)
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + r"\Z")


def selected(patterns, value):
    result = False
    for p in patterns:
        negative = p.startswith("!")
        if glob_regex(p[1:] if negative else p).match(value):
            result = not negative
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--output")
    ap.add_argument("--workflow", type=Path, default=WORKFLOW)
    args = ap.parse_args()
    wf = yaml.safe_load(args.workflow.read_text(encoding="utf-8"))
    on = wf.get("on", wf.get(True))
    push = on["push"]
    results = [{"case": "workflow YAML parses; workflow_dispatch kept", "pass": "workflow_dispatch" in on}]
    legacy_diff = subprocess.run(["git", "-c", "safe.directory=*", "diff", "--quiet", "HEAD", "--", str(LEGACY.relative_to(ROOT))], cwd=ROOT)
    results.append({"case": "legacy macos-arm64.yml identical to HEAD", "pass": legacy_diff.returncode == 0})
    plists = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve().parent / "ci_plists.py"), "check",
                             "--workflow", str(LEGACY)], cwd=ROOT)
    results.append({"case": "product/Resources plists equal the legacy workflow here-documents", "pass": plists.returncode == 0})
    for branch, want in BRANCH_CASES:
        results.append({"case": "branch %s" % branch, "pass": selected(push["branches"], branch) == want, "expected": want})
    for name, path, want in CASES:
        got = selected(push["paths"], path)
        results.append({"case": "%s (%s)" % (name, path), "pass": got == want and (not want or (ROOT / path).exists()), "expected": want, "triggers": got})
    tracked = subprocess.run(["git", "-c", "safe.directory=*", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    mirrored = {p for p in tracked if not p.startswith(EXCLUDED_PREFIXES)}
    port = {p for p in tracked if p.startswith("reunify/mac_arm64/") or p in (".github/workflows/macos-arm64-cmake.yml",
                                                                             ".github/workflows/macos-arm64.yml")}
    triggering = {p for p in tracked if selected(push["paths"], p)}
    results.append({"case": "tracked files that trigger == mirrored product inputs + port files",
                    "pass": triggering == mirrored | port,
                    "missing": sorted((mirrored | port) - triggering)[:20], "extra": sorted(triggering - mirrored - port)[:20],
                    "tracked": len(tracked), "triggering": len(triggering)})
    for r in results:
        print("[%s] %s" % ("PASS" if r["pass"] else "FAIL", r["case"]))
    failed = [r for r in results if not r["pass"]]
    print("%d/%d workflow trigger cases passed" % (len(results) - len(failed), len(results)))
    if args.output:
        Path(args.output).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
