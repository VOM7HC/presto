"""Mirror tracked Unix product files, preserving checkout modes and symlinks."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import time

from clean import clean

EXCLUDED_PREFIXES = ("reunify/", ".github/", "document/")


def log(msg):
    print("[presto-setup] " + msg, flush=True)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    """Write JSON state only when it changed (a no-op build rewrites nothing)."""
    write_if_changed(path, json.dumps(data, indent=1, sort_keys=True))


def write_if_changed(path, text):
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    return True


def mtime_ns(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


# --------------------------------------------------------------------------
# Snapshot

def tracked_files(canonical):
    """Return {path: index mode} for the tracked product files."""
    out = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-s", "-z"], cwd=canonical,
                         check=True, capture_output=True).stdout
    files = {}
    for entry in out.split(b"\0"):
        if not entry:
            continue
        meta, path = entry.split(b"\t", 1)
        mode = meta.split()[0].decode()
        path = path.decode("utf-8")
        if mode == "160000" or path.startswith(EXCLUDED_PREFIXES):
            continue
        files[path] = mode
    return files


def file_key(path):
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode):
        return ["link", os.readlink(path)]
    return [st.st_size, st.st_mtime_ns, stat.S_IMODE(st.st_mode)]


def remove_path(snapshot, path):
    if os.path.islink(path) or os.path.isfile(path):
        os.remove(path)
    elif os.path.isdir(path):
        workspace = Path(snapshot).parent
        clean(workspace, [Path(path).relative_to(workspace).as_posix()])


def checkout_mode(index_mode):
    """The permission bits `git checkout` gives a tracked file: 0777 or 0666
    (executable bit from the index) masked by the current umask."""
    umask = os.umask(0)
    os.umask(umask)
    return (0o777 if index_mode == "100755" else 0o666) & ~umask


def sync(canonical, snapshot, state_dir, *, paxage=False):
    """Mirror the canonical tracked files into the snapshot as a fresh checkout
    would lay them out: working-tree contents and timestamps, symlinks as
    links, and permission bits from the index mode and the umask (the
    canonical tree's own permission bits depend on how it was checked out).
    A file is copied or a link re-created only when its canonical or
    snapshot copy changed since the last sync."""
    t0 = time.time()
    record_path = os.path.join(state_dir, "snapshot-files.json")
    record = load_json(record_path, {})
    files = tracked_files(canonical)
    checked = set()

    def destination(rel):
        if os.path.isabs(rel) or ".." in Path(rel).parts:
            raise ValueError("Invalid snapshot path: " + rel)
        dest = os.path.join(snapshot, rel)
        parent = os.path.dirname(dest)
        if parent not in checked:
            if os.path.realpath(parent) != parent:
                raise ValueError("Snapshot parent contains a symlink: " + parent)
            checked.add(parent)
        return dest

    changed, missing = [], set()
    restored = 0
    dir_times = {}
    new_record = {}
    for rel, mode in files.items():
        src = os.path.join(canonical, rel)
        dst = destination(rel)
        try:
            src_key = file_key(src)
        except FileNotFoundError:
            missing.add(rel)  # deleted in the working tree but still tracked
            continue
        if src_key[0] != "link":
            src_key[2] = checkout_mode(mode)  # the snapshot's mode, not the canonical one
        old = record.get(rel)
        dst_key = None
        if old is not None:
            try:
                dst_key = file_key(dst)
            except FileNotFoundError:
                pass
        if old is None or old[0] != src_key or dst_key != old[1]:
            # Paxage installs source files into its staging tree as hard links
            # and sets their permissions there, which changes the snapshot
            # copy's mode (the legacy build does this to its checkout). A
            # fresh copy restores the mode and breaks the link; contents and
            # timestamps are unchanged, so it is not an input change.
            mode_only = (paxage and old is not None and old[0] == src_key and dst_key is not None
                         and dst_key[0] != "link" and old[1][0] != "link" and dst_key[:2] == old[1][:2])
            os.makedirs(os.path.dirname(dst) or snapshot, exist_ok=True)
            if mode_only:
                # Replacing the file updates its directory's timestamp, which
                # Flower's hardcoded-searches rule depends on; keep it.
                parent = os.path.dirname(dst)
                if parent not in dir_times:
                    st = os.stat(parent)
                    dir_times[parent] = (st.st_atime_ns, st.st_mtime_ns)
            if os.path.lexists(dst) or os.path.isdir(dst):
                remove_path(snapshot, dst)
            if src_key[0] == "link":
                os.symlink(src_key[1], dst)
            else:
                shutil.copyfile(src, dst, follow_symlinks=False)
                os.chmod(dst, src_key[2])
                shutil.copystat(src, dst, follow_symlinks=False)
                os.chmod(dst, src_key[2])
            dst_key = file_key(dst)
            if mode_only:
                restored += 1
            else:
                changed.append(rel)
        new_record[rel] = [src_key, dst_key]
    for parent, times in dir_times.items():
        os.utime(parent, ns=times)
    removed = []
    for rel in record:
        if rel not in files or rel in missing:
            dst = destination(rel)
            if os.path.lexists(dst):
                remove_path(snapshot, dst)
            removed.append(rel)
    save_json(record_path, new_record)
    if changed or removed or restored:
        log("snapshot: %d file(s) copied, %d removed, %d restored after packaging, %d tracked (%.1fs)"
            % (len(changed), len(removed), restored, len(new_record), time.time() - t0))
    return sorted(new_record), set(changed) | set(removed)


