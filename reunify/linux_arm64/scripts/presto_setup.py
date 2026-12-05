"""Private source snapshot, Flower source generation and source inventory for
the Linux ARM64 CMake port.

Subcommands
  configure    Sync the snapshot, run the source generation steps that Flower
               schedules for the Release .deb, and write the CMake inventory.
               Called by CMake at configure time.
  build-check  Sync the snapshot at build time and re-run each generation step
               whose inputs changed, or every step when a recorded generated
               file is missing. Fails if the regenerated inventory differs from
               the configured one (the next build then reconfigures).

The canonical checkout is only read. The snapshot (``--snapshot``) receives the
tracked product files, with their executable bits and symlinks, and the files
the generators write next to their sources (``local-tweaks.h``). Generated
sources go to ``<build>/src`` as Flower's ``build/src`` does.

The generator commands are the ones in ``platforms/flower/module.build``
(``hardcore.flow.py``, ``00-hardcore.conf.py``, ``product.flow.py`` and the Quix
overrides) with ``build/src`` replaced by the absolute generated-source root.
Each hardcore step keeps Flower's ``--make --timestamp`` dependency file and is
re-run under Flower's rule (timestamp missing or older than a listed input) or
when the sync copied one of its inputs.
"""

import argparse
import glob
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time

# Top-level paths in the checkout that are not product inputs.
EXCLUDED_PREFIXES = ("reunify/", ".github/", "document/")

# Hardcore steps in the order of the legacy Release log. The order satisfies
# Flower's dependencies: 'sources' after 'protobuf', 'strings' after the
# twelve steps hardcore.flow.py lists for it and the system defines.
HARDCORE_STEPS = ["components", "css_values", "actions", "features", "markup_names", "messages",
                  "properties", "opera_h", "pch", "system", "tweaks", "protobuf", "sources",
                  "dom_prototypes", "dom_atoms", "keys", "prefs", "probes", "viewers",
                  "stashed_defines", "strings"]

# Binaries and their component selection (compile.flow.py scanSources).
BINARIES = [
    # (CMake id, Flower binary name)
    ("opera", "opera"),
    ("gtk2", "liboperagtk2.so"),
    ("gtk3", "liboperagtk3.so"),
    ("pluginwrapper", "operapluginwrapper-native"),
    ("autoupdatechecker", "opera_autoupdatechecker"),
]

REQUIRED_OUTPUTS = ("core/pch.h", "core/pch_jumbo.h", "data/strings/build.strings",
                    "adjunct/desktop_util/search/hardcoded_searches.inl",
                    "platforms/unix/product/compilerdefines.h",
                    "modules/hardcore/setup/jumbo/sources/sources.pch")


# Keep Python bytecode caches out of the snapshot; they are not product outputs.
GENERATOR_ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
sys.dont_write_bytecode = True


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


def remove_path(path):
    if os.path.islink(path) or os.path.isfile(path):
        os.remove(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)


def checkout_mode(index_mode):
    """The permission bits `git checkout` gives a tracked file: 0777 or 0666
    (executable bit from the index) masked by the current umask."""
    umask = os.umask(0)
    os.umask(umask)
    return (0o777 if index_mode == "100755" else 0o666) & ~umask


def sync(canonical, snapshot, state_dir):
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
    changed, missing = [], set()
    restored = 0
    dir_times = {}
    new_record = {}
    for rel, mode in files.items():
        src = os.path.join(canonical, rel)
        dst = os.path.join(snapshot, rel)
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
            mode_only = (old is not None and old[0] == src_key and dst_key is not None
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
                remove_path(dst)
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
            dst = os.path.join(snapshot, rel)
            if os.path.lexists(dst):
                remove_path(dst)
            removed.append(rel)
    save_json(record_path, new_record)
    if changed or removed or restored:
        log("snapshot: %d file(s) copied, %d removed, %d restored after packaging, %d tracked (%.1fs)"
            % (len(changed), len(removed), restored, len(new_record), time.time() - t0))
    return sorted(new_record), set(changed) | set(removed)


def snapshot_identity(canonical, files):
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=canonical, capture_output=True, text=True).stdout.strip()
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "--", "."] +
                            [":(exclude)" + p.rstrip("/") for p in EXCLUDED_PREFIXES],
                            cwd=canonical, capture_output=True, text=True).stdout
    return {"head": head, "tracked_files": len(files), "tracked_modifications": status.splitlines()}


# --------------------------------------------------------------------------
# Generation

_DEP_SUBST_RE = re.compile(r'\$(\([^)]*\)|[^(])')
_DEP_COMMENT_RE = re.compile(r'(?<!\\)#.*$')


def read_dep_file(path, base):
    """Prerequisites of a GNU make dependency snippet, as Flower's
    util.readDepFile reads them: comments, $$ and $(wildcard ...) (globbed
    relative to base, Flower's working directory). Returns None when the file
    is missing or cannot be parsed (the step then runs)."""
    def subst(match):
        text = match.group(1)
        if text == "$":
            return "$"
        if len(text) == 1 or "$(" in text:
            raise ValueError("unsupported substitution $" + text)
        words = text[1:-1].replace("$$", "$").split()
        if not words or words[0] != "wildcard":
            raise ValueError("unsupported substitution $" + text)
        return " ".join(" ".join(sorted(os.path.relpath(g, base) for g in glob.glob(os.path.join(base, pat))))
                        for pat in words[1:])
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            lines = f.readlines()
    except OSError:
        return None
    res, longline = [], ""
    try:
        for line in lines:
            if line.endswith("\\\n"):
                longline += line[:-2] + " "
                continue
            longline += line
            longline = _DEP_COMMENT_RE.sub("", longline).replace(r"\#", "#")
            if longline.startswith("\t") and longline.strip():
                raise ValueError("command encountered")
            parts = longline.strip().split(":")
            longline = ""
            if len(parts) == 1 and parts[0] == "":
                continue
            if len(parts) != 2:
                raise ValueError("line syntax must be target: [prerequisites]")
            if res and parts[1].strip():
                raise ValueError("only one target is allowed to have prerequisites")
            res += _DEP_SUBST_RE.sub(subst, parts[1]).split()
        if longline:
            raise ValueError("line continuation at end of file")
    except ValueError as e:
        log("%s: %s; re-running its step" % (path, e))
        return None
    return res


class Generator:
    def __init__(self, cfg, snapshot, gen_root, state_dir):
        self.cfg = cfg
        self.snapshot = snapshot
        self.gen = gen_root
        self.state_dir = state_dir
        self.logs = os.path.join(state_dir, "logs")
        os.makedirs(self.logs, exist_ok=True)
        self.commands = {}
        self.selftest_done = False

    def run(self, name, argv, cwd=None):
        cwd = cwd or self.snapshot
        self.commands[name] = {"cwd": cwd, "argv": argv}
        logfile = os.path.join(self.logs, name + ".log")
        t0 = time.time()
        with open(logfile, "w", encoding="utf-8") as out:
            out.write("cd %s && %s\n" % (cwd, " ".join(argv)))
            out.flush()
            rc = subprocess.run(argv, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, env=GENERATOR_ENV).returncode
        if rc != 0:
            sys.stderr.write(open(logfile, encoding="utf-8", errors="replace").read()[-6000:])
            raise SystemExit("[presto-setup] %s failed with exit code %d (log: %s)" % (name, rc, logfile))
        log("%s (%.1fs)" % (name, time.time() - t0))

    def snap_rel(self, dep):
        """Snapshot-relative path of a dependency named relative to the
        snapshot root, or None for generated and system files."""
        full = os.path.normpath(os.path.join(self.snapshot, dep))
        if full.startswith(self.snapshot + os.sep):
            return os.path.relpath(full, self.snapshot)
        return None

    def out_of_date(self, target, deps, changed):
        t = mtime_ns(target)
        if t is None or deps is None:
            return True
        for d in deps:
            m = mtime_ns(os.path.join(self.snapshot, d))
            if m is None or m > t:
                return True
            rel = self.snap_rel(d)
            if rel is not None and rel in changed:
                return True
        return False

    # -- the individual Flower flows --------------------------------------

    def system_defines(self):
        # quix hardcore.flow.py hardcoreSystemDefines: only when missing.
        target = os.path.join(self.gen, "platforms/unix/product/compilerdefines.h")
        source = os.path.join(self.gen, "platforms/unix/product/compilerdefines.c")
        if not os.path.exists(target):
            os.makedirs(os.path.dirname(target), exist_ok=True)
            open(source, "w").close()
            self.run("compilerdefines", [self.cfg["c_compiler"], "-E", "-dM", "-P", "-o", target, source])

    def openssl_link(self):
        target = os.path.join(self.gen, "openssl")
        if not os.path.lexists(target):
            os.makedirs(self.gen, exist_ok=True)
            os.symlink(os.path.relpath(os.path.join(self.snapshot, "modules/libopeay/openssl"), self.gen), target)

    def hardcore_flags(self, step):
        ts = os.path.join(self.gen, "hardcore." + step)
        flags = ["--outroot=" + self.gen, "--make", "--timestamp", ts, "--with-linenumbers", "-DOPERASETUP"]
        flags += self.cfg["preprocessor_flags"]
        if step == "pch":
            flags.append("--platform_product_config=platforms/unix/product/product_config.h")
        return ts, flags

    def hardcore_step(self, step, changed, force):
        ts, flags = self.hardcore_flags(step)
        if not force and not self.out_of_date(ts, read_dep_file(ts + ".d", self.snapshot), changed):
            return False
        if not self.selftest_done:
            # hardcoreSelftest runs once before the first step that has work.
            self.run("selftest", [self.cfg["python"], "modules/hardcore/scripts/operasetup.py", "--only", "--selftest"])
            self.selftest_done = True
        if force:
            for p in (ts, ts + ".d"):
                if os.path.exists(p):
                    os.remove(p)
        os.makedirs(os.path.dirname(ts), exist_ok=True)
        self.run("hardcore-" + step, [self.cfg["python"], "modules/hardcore/scripts/operasetup.py"] + flags +
                 ["--only", "--generate_" + step])
        return True

    def hardcoded_search_deps(self):
        s = self.snapshot
        deps = ["adjunct/desktop_util/search/generate_hardcoded_searches.py", "adjunct/resources/region",
                "adjunct/resources/locale", "adjunct/resources/defaults/search.ini"]
        for pattern in ("adjunct/resources/region/*", "adjunct/resources/locale/*",
                        "adjunct/resources/region/*/search.ini", "adjunct/resources/locale/*/search.ini"):
            deps += sorted(os.path.relpath(p, s) for p in glob.glob(os.path.join(s, pattern)))
        return deps

    def hardcoded_searches(self, changed, force):
        target = os.path.join(self.gen, "desktop_util.hardcoded_searches")
        deps = self.hardcoded_search_deps()
        if not force and not self.out_of_date(target, deps, changed):
            return False
        self.run("hardcoded-searches", [self.cfg["python"], "adjunct/desktop_util/search/generate_hardcoded_searches.py",
                                        "-q", os.path.join(self.gen, "adjunct/desktop_util/search/hardcoded_searches.inl")])
        with open(target, "a"):
            pass
        os.utime(target)
        return True

    def current_outputs(self):
        files = set()
        for root, dirs, names in os.walk(self.gen):
            for name in names + [d for d in dirs if os.path.islink(os.path.join(root, d))]:
                files.add(os.path.join(root, name))
        for name in ("local-tweaks.h",):
            p = os.path.join(self.snapshot, name)
            if os.path.lexists(p):
                files.add(p)
        return files

    def run_all(self, changed, force_steps=(), producers=None):
        """Run every out-of-date step (Flower's rule), plus the steps in
        force_steps. New files are attributed to the step that created them
        in `producers` (path -> step), so a deleted generated file re-runs
        only its own step."""
        producers = producers if producers is not None else {}
        os.makedirs(self.gen, exist_ok=True)
        seen = self.current_outputs()

        def attribute(step):
            nonlocal seen
            now = self.current_outputs()
            for p in now - seen:
                producers.setdefault(p, step)
            seen = now

        self.openssl_link()
        attribute("openssl_link")
        self.system_defines()
        attribute("system_defines")
        ran = []
        for step in HARDCORE_STEPS:
            if step == "probes":
                # product.flow.py productSetup, scheduled with the hardcore setup.
                if self.hardcoded_searches(changed, "hardcoded_searches" in force_steps):
                    ran.append("hardcoded_searches")
                    attribute("hardcoded_searches")
            if self.hardcore_step(step, changed, step in force_steps):
                ran.append(step)
                attribute(step)
        for rel in REQUIRED_OUTPUTS:
            if not os.path.exists(os.path.join(self.gen, rel)):
                raise SystemExit("[presto-setup] the generators did not produce %s" % rel)
        return ran


def generated_files(gen_root, snapshot, tracked):
    """Every file the generators wrote: the generated-source root and the
    untracked files in the snapshot. Python bytecode caches are not outputs:
    Paxage and the generators import modules from the snapshot, so
    __pycache__ appears there during the build (unless PYTHONDONTWRITEBYTECODE
    is set) and must not make the next no-op build rewrite the record."""
    result = []
    for root, dirs, names in os.walk(gen_root):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in names + [d for d in dirs if os.path.islink(os.path.join(root, d))]:
            full = os.path.join(root, name)
            result.append(full)
    tracked_set = set(tracked)
    for root, dirs, names in os.walk(snapshot):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for name in names:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, snapshot)
            if rel not in tracked_set:
                result.append(full)
    return sorted(result)


def hardcore_inputs(gen_root, snapshot, steps):
    """Snapshot-relative product files named by the given steps' dep files."""
    inputs = set()
    for step in steps:
        for dep in read_dep_file(os.path.join(gen_root, "hardcore." + step + ".d"), snapshot) or []:
            full = os.path.normpath(os.path.join(snapshot, dep))
            if full.startswith(snapshot + os.sep):
                inputs.add(os.path.relpath(full, snapshot))
    return inputs


# --------------------------------------------------------------------------
# Inventory (compile.flow.py scanSources)

def load_modules(snapshot):
    """otree.modules from the snapshot's own Flower module discovery."""
    cwd = os.getcwd()
    sys.path.insert(0, os.path.join(snapshot, "platforms/flower"))
    try:
        os.chdir(snapshot)
        sys.modules.pop("otree", None)
        import otree  # noqa: E402  (Flower's readme.txt parser)
        return set(otree.modules)
    finally:
        os.chdir(cwd)
        sys.path.pop(0)


def read_list(path):
    with open(path, encoding="utf-8") as f:
        return [line.strip() for line in f]


def scan_sources(binary, gen_root, modules):
    path = os.path.join(gen_root, "modules/hardcore/setup/jumbo/sources")  # Release: --jumbo
    in_tree = lambda f: f and "/".join(f.split("/")[:2]) in modules
    sources = {}
    if binary == "opera":
        for pch in ("nopch", "pch", "pch_jumbo", "pch_system_includes"):
            for f in read_list(os.path.join(path, "sources." + pch)):
                if in_tree(f):
                    sources[f] = pch
        for component_file in glob.glob(os.path.join(path, "sources.component_*")):
            if os.path.basename(component_file) != "sources.component_framework":
                for f in read_list(component_file):
                    if f in sources:
                        del sources[f]
    elif binary.startswith("operapluginwrapper-"):
        for component in ("framework", "plugin"):
            for f in read_list(os.path.join(path, "sources.component_" + component)):
                if in_tree(f):
                    sources[f] = "pch"
    else:
        for f in read_list(os.path.join(path, "sources.component_" + binary)):
            if in_tree(f):
                sources[f] = "pch"
    return sources


def cmake_quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace(";", "\\;") + '"'


def cmake_list(name, values):
    lines = ["set(%s" % name]
    lines += ["  " + cmake_quote(v) for v in values]
    lines.append(")")
    return "\n".join(lines) + "\n"


def write_inventory(args, tracked, gen_files):
    modules = load_modules(args.snapshot)
    text = ["# Generated by presto_setup.py from the Flower source lists. Do not edit.\n"]
    summary = {}
    for ident, binary in BINARIES:
        sources = scan_sources(binary, args.gen, modules)
        paths, groups = [], []
        for src, pch in sources.items():
            if not src.endswith((".cpp", ".c")):
                raise SystemExit("[presto-setup] unsupported source type for %s: %s" % (binary, src))
            if src.endswith(".c"):
                pch = "nopch"  # compile.flow.py: C sources never use a PCH
            generated = os.path.join(args.gen, src)
            # compileSource: the generated copy wins when it exists.
            paths.append(generated if os.path.exists(generated) else os.path.join(args.snapshot, src))
            groups.append(pch)
        text.append(cmake_list("PRESTO_%s_SOURCES" % ident, paths))
        text.append(cmake_list("PRESTO_%s_PCH_GROUPS" % ident, groups))
        summary[binary] = {"sources": len(paths),
                           "generated": sum(1 for p in paths if p.startswith(args.gen + os.sep)),
                           "groups": {g: groups.count(g) for g in sorted(set(groups))}}
    text.append(cmake_list("PRESTO_GENERATED_FILES", gen_files))
    text.append(cmake_list("PRESTO_SNAPSHOT_FILES", [os.path.join(args.snapshot, f) for f in tracked]))
    inventory = "".join(text)
    changed = write_if_changed(os.path.join(args.state, "inventory.cmake"), inventory)
    save_json(os.path.join(args.state, "inventory-summary.json"), summary)
    return inventory, changed, summary


def inventory_inputs(args, tracked):
    """Canonical files whose change alters the inventory: the inputs of the
    'sources' and 'protobuf' steps and the module registries Flower reads."""
    tracked_set = set(tracked)
    rels = hardcore_inputs(args.gen, args.snapshot, ["sources", "protobuf"])
    rels |= {"adjunct/readme.txt", "modules/readme.txt", "data/readme.txt", "platforms/readme.txt",
             "platforms/flower/otree.py"}
    rels |= {f for f in tracked_set if f.startswith("modules/hardcore/scripts/") and f.endswith(".py")}
    canonical = sorted(os.path.join(args.canonical, r) for r in rels if r in tracked_set)
    text = cmake_list("PRESTO_INVENTORY_INPUTS", canonical)
    write_if_changed(os.path.join(args.state, "inventory-inputs.cmake"), text)


def save_commands(state, commands):
    """Keep the last command line of every generator step that has run."""
    path = os.path.join(state, "generator-commands.json")
    record = load_json(path, {})
    if not isinstance(record, dict):
        record = {}
    record.update(commands)
    save_json(path, record)


# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("configure", "build-check"))
    ap.add_argument("--canonical", required=True)
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--gen", required=True, help="generated-source root (Flower build/src)")
    ap.add_argument("--state", required=True)
    ap.add_argument("--config", required=True, help="JSON written by CMake: python, c_compiler, preprocessor_flags")
    args = ap.parse_args()
    for name in ("canonical", "snapshot", "gen", "state"):
        setattr(args, name, os.path.abspath(getattr(args, name)))
    os.makedirs(args.snapshot, exist_ok=True)
    os.makedirs(args.state, exist_ok=True)
    with open(args.config, encoding="utf-8") as f:
        cfg = json.load(f)

    # The generators must see their own configuration, not CMake's settings
    # (the Flower job sets PYTHON only).
    tracked, changed = sync(args.canonical, args.snapshot, args.state)
    generator = Generator(cfg, args.snapshot, args.gen, args.state)
    record_path = os.path.join(args.state, "generated-files.json")
    recorded = load_json(record_path, [])
    producers_path = os.path.join(args.state, "generated-producers.json")
    producers = load_json(producers_path, {})
    missing = [p for p in recorded if not os.path.lexists(p)]
    force_steps = set()
    if missing:
        # selftest's outputs (local-tweaks.h) come back with any hardcore step.
        force_steps = {producers.get(p, "*") for p in missing}
        if "*" in force_steps:
            force_steps = set(HARDCORE_STEPS) | {"hardcoded_searches"}
        force_steps = {("components" if s == "selftest" else s) for s in force_steps}
        log("%d recorded generated file(s) missing (first: %s); re-running: %s"
            % (len(missing), missing[0], ", ".join(sorted(force_steps))))
    ran = generator.run_all(changed, force_steps, producers)
    if ran:
        log("ran: " + ", ".join(ran))
    gen_files = generated_files(args.gen, args.snapshot, tracked)
    still_missing = [p for p in missing if not os.path.lexists(p)]
    if still_missing:
        raise SystemExit("[presto-setup] re-running the generators did not restore %s" % still_missing[0])
    producers = {p: s for p, s in producers.items() if os.path.lexists(p)}
    save_json(producers_path, producers)
    save_json(record_path, gen_files)
    configured = os.path.join(args.state, "inventory.cmake")
    previous = open(configured, encoding="utf-8").read() if os.path.exists(configured) else None

    if args.mode == "configure":
        _, wrote, summary = write_inventory(args, tracked, gen_files)
        inventory_inputs(args, tracked)
        save_json(os.path.join(args.state, "snapshot-identity.json"), snapshot_identity(args.canonical, tracked))
        save_commands(args.state, generator.commands)
        for binary, info in summary.items():
            log("%s: %d sources (%d generated) %s" % (binary, info["sources"], info["generated"], info["groups"]))
        return 0

    # build-check: the inventory must not change behind CMake's back.
    if ran:
        save_commands(args.state, generator.commands)
        inventory, wrote, _ = write_inventory(args, tracked, gen_files)
        if previous is not None and inventory != previous:
            raise SystemExit("[presto-setup] the source inventory changed during the build; "
                             "build again to reconfigure with the new inventory")
    return 0


if __name__ == "__main__":
    sys.exit(main())
