"""Checks the comparison trigger of .github/workflows/macos-arm64-cmake.yml.

Check that manual dispatch always runs the comparison.

  python -I reunify/mac_arm64/scripts/test_workflow_trigger.py [--output result.json]
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github/workflows/macos-arm64-cmake.yml"
LEGACY = ROOT / ".github/workflows/macos-arm64.yml"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--output")
    ap.add_argument("--workflow", type=Path, default=WORKFLOW)
    args = ap.parse_args()
    wf = yaml.safe_load(args.workflow.read_text(encoding="utf-8"))
    on = wf.get("on", wf.get(True))
    jobs = wf.get("jobs", {})
    comparison = jobs.get("compare_union", {})
    results = [
        {"case": "manual dispatch only", "pass": set(on or {}) == {"workflow_dispatch"}},
        {"case": "unconditional comparison only", "pass": set(jobs) == {"compare_union"} and "if" not in comparison},
    ]
    legacy_diff = subprocess.run(["git", "-c", "safe.directory=*", "diff", "--quiet", "HEAD", "--", str(LEGACY.relative_to(ROOT))], cwd=ROOT)
    results.append({"case": "legacy macos-arm64.yml identical to HEAD", "pass": legacy_diff.returncode == 0})
    plists = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve().parent / "ci_plists.py"), "check",
                             "--workflow", str(LEGACY)], cwd=ROOT)
    results.append({"case": "product/Resources plists equal the legacy workflow here-documents", "pass": plists.returncode == 0})
    for r in results:
        print("[%s] %s" % ("PASS" if r["pass"] else "FAIL", r["case"]))
    failed = [r for r in results if not r["pass"]]
    print("%d/%d workflow trigger cases passed" % (len(results) - len(failed), len(results)))
    if args.output:
        Path(args.output).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
