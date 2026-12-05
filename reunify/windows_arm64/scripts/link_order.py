"""Compare the link input order of one project in two detailed MSBuild logs.

Replay a binary log first:  MSBuild.exe build.binlog -noconlog -flp:v=detailed;logfile=detailed.log

  python link_order.py --a legacy=detailed1.log --b cmake=detailed2.log --marker opera.res --output order.json
"""
import argparse
import json
import os
from pathlib import Path


def link_sources(path, marker):
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    best = None
    for i, line in enumerate(lines):
        if line.strip() == "Sources=":
            j, items = i + 1, []
            while j < len(lines) and lines[j].startswith("          "):
                items.append(lines[j].strip())
                j += 1
            objs = [x for x in items if x.lower().endswith((".obj", ".res", ".lib"))]
            if any(os.path.basename(x).lower() == marker for x in objs):
                best = objs
    return [os.path.basename(x).lower() for x in best or []]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    p.add_argument("--marker", required=True, help="file name that identifies the link (e.g. opera.res)")
    p.add_argument("--output", required=True)
    args = p.parse_args()
    (la, fa), (lb, fb) = (s.split("=", 1) for s in (args.a, args.b))
    a, b = link_sources(fa, args.marker.lower()), link_sources(fb, args.marker.lower())
    first = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), None)
    res = {"marker": args.marker, la: len(a), lb: len(b), "same_order": a == b, "same_set": sorted(a) == sorted(b),
           "first_difference": None if first is None else {"index": first, la: a[first], lb: b[first]},
           "only_" + la: sorted(set(a) - set(b)), "only_" + lb: sorted(set(b) - set(a)),
           la + "_order": a, lb + "_order": b}
    Path(args.output).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if not k.endswith("_order")}, indent=1))


if __name__ == "__main__":
    main()
