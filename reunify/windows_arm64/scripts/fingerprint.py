"""Fingerprint the canonical checkout to prove a build left it untouched.

Records every file under the checkout except .git/ and the reunify Release
workspaces (reunify/*/out/): relative path, size and modification time, plus the
SHA-256 of each tracked file. Comparing two fingerprints lists added, removed
and changed files.

  python fingerprint.py take --root D:\\Projects\\presto --output before.json
  python fingerprint.py diff --before before.json --after after.json --output diff.json
"""

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path


def excluded(rel):
    parts = rel.split("/")
    return parts[0] == ".git" or (len(parts) > 2 and parts[0] == "reunify" and parts[2] == "out")


def take(root):
    root = os.path.abspath(root)
    tracked = set(p.decode("utf-8") for p in subprocess.run(
        ["git", "-c", "core.quotepath=off", "ls-files", "-z"], cwd=root, check=True,
        capture_output=True).stdout.split(b"\0") if p)
    files = {}
    for dirpath, dirnames, names in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root).replace(os.sep, "/")
        rel_dir = "" if rel_dir == "." else rel_dir + "/"
        dirnames[:] = [d for d in dirnames if not excluded(rel_dir + d)]
        for name in names:
            rel = rel_dir + name
            if excluded(rel):
                continue
            st = os.stat(os.path.join(dirpath, name))
            entry = {"size": st.st_size, "mtime_ns": st.st_mtime_ns}
            if rel in tracked:
                h = hashlib.sha256()
                with open(os.path.join(dirpath, name), "rb") as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
                entry["sha256"] = h.hexdigest()
            files[rel] = entry
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    return {"root": root, "head": head, "files": len(files), "tracked_hashed": sum("sha256" in e for e in files.values()),
            "digest": digest, "entries": files}


def diff(before, after):
    a, b = before["entries"], after["entries"]
    changed = sorted(p for p in set(a) & set(b) if a[p] != b[p])
    return {"untouched": a == b, "before_digest": before["digest"], "after_digest": after["digest"],
            "files": [before["files"], after["files"]],
            "added": sorted(set(b) - set(a)), "removed": sorted(set(a) - set(b)), "changed": changed}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("take")
    t.add_argument("--root", required=True)
    t.add_argument("--output", required=True)
    d = sub.add_parser("diff")
    d.add_argument("--before", required=True)
    d.add_argument("--after", required=True)
    d.add_argument("--output", required=True)
    args = p.parse_args()
    if args.cmd == "take":
        fp = take(args.root)
        Path(args.output).write_text(json.dumps(fp) + "\n", encoding="utf-8")
        print("%s: %d files (%d tracked, hashed), digest %s" % (fp["root"], fp["files"], fp["tracked_hashed"], fp["digest"]))
    else:
        r = diff(json.loads(Path(args.before).read_text(encoding="utf-8")),
                 json.loads(Path(args.after).read_text(encoding="utf-8")))
        Path(args.output).write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
        print("untouched=%s added=%d removed=%d changed=%d" % (r["untouched"], len(r["added"]), len(r["removed"]), len(r["changed"])))
        for k in ("added", "removed", "changed"):
            for path in r[k][:20]:
                print("  %s %s" % (k, path))
        if not r["untouched"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
