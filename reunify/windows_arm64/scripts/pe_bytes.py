"""Characterize byte differences inside equally sized PE sections.

For each section with the same raw size in both files, reports the number of
differing bytes and of contiguous differing runs, and the longest run. Code
that only moved relative to the data it references differs in short runs (the
4-byte RIP-relative displacements and 8-byte absolute addresses), not in long
blocks.

  python pe_bytes.py --a legacy/Opera.dll --b cmake/Opera.dll [--output result.json]
"""
import argparse
import json
import sys
from pathlib import Path

# Python ignores PYTHONDONTWRITEBYTECODE under -I: keep the port-module import
# from writing __pycache__ into the checkout that verify.ps1 fingerprints.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare import PE


def runs(x, y):
    n = min(len(x), len(y))
    out, i = [], 0
    while i < n:
        if x[i] != y[i]:
            j = i
            while j < n and x[j] != y[j]:
                j += 1
            out.append((i, j - i))
            i = j
        else:
            i += 1
    return out


def section_bytes(path):
    data = Path(path).read_bytes()
    pe = PE(data)
    return {s["name"]: data[s["raw_pointer"]:s["raw_pointer"] + s["raw_size"]] for s in pe.sections}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    p.add_argument("--output")
    args = p.parse_args()
    a, b = section_bytes(args.a), section_bytes(args.b)
    result = {}
    for name in a:
        if name not in b or len(a[name]) != len(b[name]):
            result[name] = {"comparable": False}
            continue
        r = runs(a[name], b[name])
        hist = {}
        for _, length in r:
            key = str(length) if length <= 8 else ">8"
            hist[key] = hist.get(key, 0) + 1
        result[name] = {"comparable": True, "bytes": len(a[name]), "differing_bytes": sum(l for _, l in r),
                        "differing_runs": len(r), "longest_run": max((l for _, l in r), default=0),
                        "run_length_histogram": hist}
    text = json.dumps({"a": args.a, "b": args.b, "sections": result}, indent=1)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
