"""`stage` step: copy the assembled Opera.app to stage/ and package the DMG.

The bundle in products/Release is compared with the one staged last time by a
digest of every path, type, permission bits, symlink target and file content.
Only when it differs (or stage/ or the DMG is missing) is stage/Opera.app
replaced with a ``ditto`` copy and the DMG rebuilt from it with the legacy
packaging commands (scripts/make_dmg.sh). The SHA-256 of the new DMG is written
next to it. An unchanged build therefore rewrites nothing here.
"""

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from clean import clean


def log(msg):
    print("[stage] " + msg, flush=True)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def digest(root, cache):
    """Digest of a bundle tree; file hashes are cached by (size, mtime, inode)."""
    h = hashlib.sha256()
    new_cache = {}
    for dirpath, dirs, files in os.walk(root):
        dirs.sort()
        rel_dir = os.path.relpath(dirpath, root)
        st = os.lstat(dirpath)
        h.update(("d %s %o\n" % (rel_dir, stat.S_IMODE(st.st_mode))).encode())
        entries = sorted(files + [d for d in dirs if os.path.islink(os.path.join(dirpath, d))])
        for name in entries:
            p = os.path.join(dirpath, name)
            rel = os.path.normpath(os.path.join(rel_dir, name))
            st = os.lstat(p)
            if stat.S_ISLNK(st.st_mode):
                h.update(("l %s %s\n" % (rel, os.readlink(p))).encode())
                continue
            key = "%d:%d:%d" % (st.st_size, st.st_mtime_ns, st.st_ino)
            c = cache.get(rel)
            content = c[1] if c and c[0] == key else sha256(p)
            new_cache[rel] = [key, content]
            h.update(("f %s %o %s\n" % (rel, stat.S_IMODE(st.st_mode), content)).encode())
    return h.hexdigest(), new_cache


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app", required=True)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--dmg", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--make-dmg", required=True)
    ap.add_argument("--arch", choices=("x86_64", "arm64"), required=True)
    args = ap.parse_args()
    state_file = os.path.join(args.state, "stage-state.json")
    try:
        state = json.load(open(state_file))
    except (OSError, ValueError):
        state = {}
    if not os.path.isdir(args.app):
        raise SystemExit("[stage] %s does not exist" % args.app)
    d, cache = digest(args.app, state.get("cache", {}))
    staged = os.path.join(args.stage, "Opera.app")
    sha_file = args.dmg + ".sha256"
    if (state.get("digest") == d and os.path.isdir(staged) and os.path.isfile(args.dmg)
            and os.path.isfile(sha_file) and sha256(args.dmg) == state.get("dmg_sha256")
            and digest(staged, {})[0] == d):
        log("Opera.app unchanged; stage and DMG are up to date")
        if cache != state.get("cache"):
            state["cache"] = cache
            json.dump(state, open(state_file, "w"), indent=1)
        return 0
    if os.path.lexists(staged):
        clean(Path(args.stage).parent, ["stage/Opera.app"])
    os.makedirs(args.stage, exist_ok=True)
    subprocess.run(["ditto", args.app, staged], check=True)
    for p in (args.dmg, sha_file):
        if os.path.exists(p):
            os.remove(p)
    tmp = os.path.join(os.path.dirname(args.dmg), ".dmg-staging")
    if os.path.lexists(tmp):
        clean(Path(args.stage).parent, ["packages/.dmg-staging"])
    subprocess.run(["/bin/sh", args.make_dmg, staged, args.dmg, tmp, args.arch], check=True)
    clean(Path(args.stage).parent, ["packages/.dmg-staging"])
    dmg_sha = sha256(args.dmg)
    with open(sha_file, "w") as f:
        f.write("%s  %s\n" % (dmg_sha, os.path.basename(args.dmg)))
    state = {"digest": d, "cache": cache, "dmg_sha256": dmg_sha}
    json.dump(state, open(state_file, "w"), indent=1)
    log("staged %s and packaged %s (sha256 %s)" % (staged, args.dmg, dmg_sha))
    return 0


if __name__ == "__main__":
    sys.exit(main())
