"""Private source snapshot, legacy source generation and source inventory for
the macOS ARM64 CMake port.

Subcommands
  configure    Sync the snapshot, run the legacy generation steps and write the
               CMake inventory. Called by the driver project at configure time.
  build-check  The same at build time. Each step re-runs only when its inputs
               changed or one of its recorded outputs is missing, and every
               file is written only when its content changes, so an unchanged
               build rewrites nothing. The inventory is rewritten only when the
               source lists change; the product project then reconfigures
               before it is built (scripts/product_build.py).

The canonical checkout is only read. The snapshot (``--snapshot``) receives the
tracked product files with their index modes and symlinks, plus the two
Resources plists the legacy job writes (``product/Info.plist`` and
``product/version.plist``, checked against the workflow by ci_plists.py). The
generators write their in-tree outputs inside the snapshot exactly as the legacy
job writes them inside its checkout.

The generation commands are the legacy job's, in its order:

  sourcessetup.py --ignore-missing-sources            (workflow, from the root)
  prebuildscript.pl Release 0 arm64, which runs
    createdefaultfiles.pl                             (cd platforms/mac/scripts)
    operasetup.py ... --generate_pch                  (cd <products dir>)
    generate_hardcoded_searches.py
    buildproject.py <root> project-skeleton.txt 0

operasetup.py additionally gets ``--timestamp`` so its dependency file decides
when the pair sourcessetup/operasetup re-runs. The framework ``Headers`` part of
prebuildscript.pl belongs to the bundle and is done by the product project.
buildproject.py writes ``platforms/mac/Opera.xcodeproj`` in the snapshot; its
Sources build phases are the source inventory (plain sources, Mac filters,
per-target membership and order).
"""

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time

EXCLUDED_PREFIXES = ("reunify/", ".github/", "document/")

# Sources build phases of project-skeleton.txt.
SOURCE_PHASES = {
    "FRAMEWORK": "48667D370861A9C9004AF9C4",     # OperaFramework
    "APP": "484462350864512A00B1C22D",           # OperaApp
    "PLUGINWRAPPER": "4874556913E01D5E00F496EA",  # PluginWrapper64
}
COMPILED = (".c", ".cpp", ".m", ".mm")

# Untracked paths in the snapshot that are not outputs of the generation chain:
# the plist overlay, and what the resource stage (buildresources.pl) writes.
NOT_CHAIN_OUTPUTS = ("platforms/mac/Resources/Info.plist", "platforms/mac/Resources/version.plist",
                     "build/", "data/i18ndata/tables/")

GENERATOR_ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
for _k in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL"):
    GENERATOR_ENV.pop(_k, None)
sys.dont_write_bytecode = True


def log(msg):
    print("[presto-setup] " + msg, flush=True)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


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


def save_json(path, data):
    return write_if_changed(path, json.dumps(data, indent=1, sort_keys=True) + "\n")


def mtime_ns(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


def cmake_quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace(";", "\\;") + '"'


def cmake_list(name, values):
    return "set(%s\n%s)\n" % (name, "".join("  %s\n" % cmake_quote(v) for v in values))


# --------------------------------------------------------------------------
# Snapshot (same rules as the Linux x64 port)

def tracked_files(canonical):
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
    umask = os.umask(0)
    os.umask(umask)
    return (0o777 if index_mode == "100755" else 0o666) & ~umask


def sync(canonical, snapshot, state_dir, files):
    """Mirror the tracked product files into the snapshot as a fresh checkout
    lays them out (contents and timestamps from the working tree, symlinks as
    links, permission bits from the index mode under the umask). A file is
    copied only when its canonical or snapshot copy changed since the last
    sync. Returns the set of changed or removed relative paths."""
    t0 = time.time()
    record_path = os.path.join(state_dir, "snapshot-files.json")
    record = load_json(record_path, {})
    changed, missing = [], set()
    new_record = {}
    for rel, mode in files.items():
        src = os.path.join(canonical, rel)
        dst = os.path.join(snapshot, rel)
        try:
            src_key = file_key(src)
        except FileNotFoundError:
            missing.add(rel)
            continue
        if src_key[0] != "link":
            src_key[2] = checkout_mode(mode)
        old = record.get(rel)
        dst_key = None
        if old is not None:
            try:
                dst_key = file_key(dst)
            except FileNotFoundError:
                pass
        if old is None or old[0] != src_key or dst_key != old[1]:
            os.makedirs(os.path.dirname(dst) or snapshot, exist_ok=True)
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
            changed.append(rel)
        new_record[rel] = [src_key, dst_key]
    removed = []
    for rel in record:
        if rel not in files or rel in missing:
            dst = os.path.join(snapshot, rel)
            if os.path.lexists(dst):
                remove_path(dst)
            removed.append(rel)
    save_json(record_path, new_record)
    if changed or removed:
        log("snapshot: %d file(s) copied, %d removed, %d tracked (%.1fs)"
            % (len(changed), len(removed), len(new_record), time.time() - t0))
    return set(changed) | set(removed)


def overlay_plists(product_dir, snapshot):
    """The gitignored Resources plists, written as the legacy job writes them.
    Returns True when one was (re)written."""
    wrote = False
    for name in ("Info.plist", "version.plist"):
        src = os.path.join(product_dir, name)
        dst = os.path.join(snapshot, "platforms/mac/Resources", name)
        data = open(src, "rb").read()
        try:
            if open(dst, "rb").read() == data:
                continue
        except OSError:
            pass
        with open(dst, "wb") as f:
            f.write(data)
        os.chmod(dst, checkout_mode("100644"))
        wrote = True
    return wrote


# --------------------------------------------------------------------------
# Generation

_DEP_SUBST_RE = re.compile(r'\$(\([^)]*\)|[^(])')
_DEP_COMMENT_RE = re.compile(r'(?<!\\)#.*$')


def read_dep_file(path, base):
    """Prerequisites of a make dependency snippet written by --timestamp
    (comments, $$ and $(wildcard ...) handled as Flower's readDepFile does).
    Relative names are resolved against base. None when missing or unparsable."""
    def subst(match):
        text = match.group(1)
        if text == "$":
            return "$"
        words = text[1:-1].replace("$$", "$").split() if len(text) > 1 else []
        if not words or words[0] != "wildcard":
            raise ValueError("unsupported substitution $" + text)
        return " ".join(" ".join(sorted(glob.glob(os.path.join(base, pat)))) for pat in words[1:])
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
            parts = longline.strip().split(":", 1)
            longline = ""
            if len(parts) == 1 and parts[0] == "":
                continue
            if len(parts) != 2:
                raise ValueError("line syntax must be target: [prerequisites]")
            res += _DEP_SUBST_RE.sub(subst, parts[1]).split()
    except ValueError as e:
        log("%s: %s; re-running its step" % (path, e))
        return None
    return [os.path.normpath(d if os.path.isabs(d) else os.path.join(base, d)) for d in res]


class Setup:
    def __init__(self, args):
        self.args = args
        self.snapshot = args.snapshot
        self.state = args.state
        self.products = args.products
        self.logs = os.path.join(self.state, "logs")
        os.makedirs(self.logs, exist_ok=True)
        os.makedirs(self.products, exist_ok=True)
        cfg = load_json(args.config, {})
        self.python = cfg.get("python") or sys.executable
        self.perl = cfg.get("perl") or "perl"
        # prebuildscript.pl: $project_dir = <root>/platforms/mac,
        # $root_folder = $project_dir."/../../", $scripts_dir = $project_dir."/scripts/".
        self.project_dir = os.path.join(self.snapshot, "platforms/mac")
        self.root_folder = self.project_dir + "/../../"
        self.scripts_dir = self.project_dir + "/scripts/"
        self.commands = load_json(os.path.join(self.state, "generator-commands.json"), {})
        self.ran = []

    def run(self, name, argv, cwd, shell=False):
        self.commands[name] = {"cwd": cwd, "argv": argv}
        logfile = os.path.join(self.logs, name + ".log")
        t0 = time.time()
        with open(logfile, "w", encoding="utf-8") as out:
            out.write("cd %s && %s\n" % (cwd, argv if shell else " ".join(argv)))
            out.flush()
            rc = subprocess.run(argv, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, env=GENERATOR_ENV,
                                shell=shell).returncode
        self.ran.append(name)
        log("%s (%.1fs, exit %d)" % (name, time.time() - t0, rc))
        return rc, logfile

    def fail(self, name, rc, logfile):
        sys.stderr.write(open(logfile, encoding="utf-8", errors="replace").read()[-6000:])
        raise SystemExit("[presto-setup] %s failed with exit code %d (log: %s)" % (name, rc, logfile))

    # -- legacy steps ------------------------------------------------------

    def operasetup_stamp(self):
        return os.path.join(self.state, "operasetup.stamp")

    def operasetup_out_of_date(self, changed):
        ts = self.operasetup_stamp()
        t = mtime_ns(ts)
        deps = read_dep_file(ts + ".d", self.products)
        if t is None or deps is None:
            return "no dependency record"
        for d in deps:
            m = mtime_ns(d)
            if m is None:
                return "missing input " + d
            if m > t:
                return "input newer than the stamp: " + d
            if d.startswith(self.snapshot + os.sep) and os.path.relpath(d, self.snapshot) in changed:
                return "input changed by the sync: " + d
        return None

    def sourcessetup(self):
        # Workflow: python3 modules/hardcore/scripts/sourcessetup.py --ignore-missing-sources (0 or 2)
        rc, logfile = self.run("sourcessetup", [self.python, "modules/hardcore/scripts/sourcessetup.py",
                                                "--ignore-missing-sources"], cwd=self.snapshot)
        if rc not in (0, 2):
            self.fail("sourcessetup", rc, logfile)

    def createdefaultfiles(self):
        # prebuildscript.pl: cd "$scripts_dir"; perl createdefaultfiles.pl "$project_dir"
        if os.path.exists(os.path.join(self.snapshot, "doxyrun.ini")):
            return
        rc, logfile = self.run("createdefaultfiles", [self.perl, "createdefaultfiles.pl", self.project_dir],
                               cwd=self.scripts_dir)
        if rc != 0:
            self.fail("createdefaultfiles", rc, logfile)

    def operasetup(self):
        # prebuildscript.pl (Release): cd "$target_build_dir"; "$python" -W ignore operasetup.py
        #   -I"$root" --platform_product_config="platforms/mac/product_config.h" -D_MACINTOSH_
        #   -DFEATURE_SELFTEST=NO --mainline_configuration=current
        #   --platform_product_config=platforms/mac/product_config.h -I"$root" --generate_pch
        ts = self.operasetup_stamp()
        argv = [self.python, "-W", "ignore", self.root_folder + "modules/hardcore/scripts/operasetup.py",
                "-I" + self.root_folder, "--platform_product_config=platforms/mac/product_config.h",
                "-D_MACINTOSH_", "-DFEATURE_SELFTEST=NO", "--mainline_configuration=current",
                "--platform_product_config=platforms/mac/product_config.h", "-I" + self.root_folder,
                "--generate_pch", "--timestamp=" + ts]
        for p in (ts, ts + ".d"):
            if os.path.exists(p):
                os.remove(p)
        rc, logfile = self.run("operasetup", argv, cwd=self.products)
        if rc not in (0, 2):
            self.fail("operasetup", rc, logfile)

    def hardcoded_searches(self):
        # prebuildscript.pl: "$python" "$root/adjunct/desktop_util/search/generate_hardcoded_searches.py"
        # (writes hardcoded_searches.inl only when its content changes)
        rc, logfile = self.run("hardcoded_searches",
                               [self.python, self.root_folder + "adjunct/desktop_util/search/generate_hardcoded_searches.py"],
                               cwd=self.snapshot)
        if rc != 0:
            self.fail("hardcoded_searches", rc, logfile)

    def buildproject(self):
        # prebuildscript.pl: "$python" "$scripts_dir/buildproject.py" "$root" "$scripts_dir/project-skeleton.txt" 0
        # (the workflow creates platforms/mac/Opera.xcodeproj first; the project is
        # rewritten only when its source list changes)
        os.makedirs(os.path.join(self.project_dir, "Opera.xcodeproj"), exist_ok=True)
        rc, logfile = self.run("buildproject", [self.python, self.scripts_dir + "buildproject.py", self.root_folder,
                                                self.scripts_dir + "project-skeleton.txt", "0"], cwd=self.snapshot)
        if rc != 0:
            self.fail("buildproject", rc, logfile)

    # -- generated-file bookkeeping ----------------------------------------

    def untracked(self, tracked):
        out = set()
        for root, dirs, names in os.walk(self.snapshot):
            rel_root = os.path.relpath(root, self.snapshot)
            if rel_root == ".":
                rel_root = ""
            for name in names + [d for d in dirs if os.path.islink(os.path.join(root, d))]:
                rel = os.path.join(rel_root, name) if rel_root else name
                if rel in tracked or rel.startswith(NOT_CHAIN_OUTPUTS) or "/__pycache__/" in "/" + rel:
                    continue
                out.add(rel)
        return out

    def generate(self, tracked, changed, force):
        record_path = os.path.join(self.state, "generated-files.json")
        record = load_json(record_path, [])
        missing = [r for r in record if not os.path.lexists(os.path.join(self.snapshot, r))]
        reason = "forced" if force else (("generated file missing: " + missing[0]) if missing
                                         else self.operasetup_out_of_date(changed))
        chain_wrote = False
        if reason:
            log("generation chain: " + reason)
            t0 = time.time_ns()
            self.sourcessetup()
            self.createdefaultfiles()
            self.operasetup()
            chain_wrote = True
        else:
            t0 = time.time_ns()
            self.createdefaultfiles()
        before = self.inventory_text()
        self.hardcoded_searches()
        self.buildproject()
        files = self.untracked(tracked)
        if chain_wrote or not record:
            gen = sorted(set(record) & files | {f for f in files if (mtime_ns(os.path.join(self.snapshot, f)) or 0) >= t0}
                         if record else files)
            save_json(record_path, gen)
        else:
            gen = record
        wrote = any((mtime_ns(os.path.join(self.snapshot, f)) or 0) >= t0 for f in gen)
        return gen, wrote or before != self.inventory_text()

    # -- inventory ---------------------------------------------------------

    def pbxproj(self):
        return os.path.join(self.project_dir, "Opera.xcodeproj", "project.pbxproj")

    def inventory_text(self):
        try:
            return open(self.pbxproj(), encoding="utf-8").read()
        except OSError:
            return None

    def inventory(self):
        text = self.inventory_text()
        if text is None:
            raise SystemExit("[presto-setup] buildproject.py did not write " + self.pbxproj())
        filerefs = {}
        for m in re.finditer(r"^\t\t([0-9A-F]{24}) /\* [^*]* \*/ = \{isa = PBXFileReference; [^\n]*?path = (\"[^\"]*\"|[^;]*); "
                             r"sourceTree = \"?([^\";]*)\"?; \};$", text, re.M):
            filerefs[m.group(1)] = (m.group(2).strip('"'), m.group(3))
        buildfiles = dict(re.findall(r"^\t\t([0-9A-F]{24}) /\* [^*]* in Sources \*/ = \{isa = PBXBuildFile; fileRef = ([0-9A-F]{24}) ",
                                     text, re.M))
        lists = {}
        for key, phase in SOURCE_PHASES.items():
            m = re.search(r"^\t\t%s /\* Sources \*/ = \{\n\t\t\tisa = PBXSourcesBuildPhase;\n.*?files = \(\n(.*?)\t\t\t\);" % phase,
                          text, re.M | re.S)
            if not m:
                raise SystemExit("[presto-setup] Sources phase %s (%s) not found" % (phase, key))
            out = []
            for ref in re.findall(r"^\t\t\t\t([0-9A-F]{24}) /\*", m.group(1), re.M):
                path, tree = filerefs[buildfiles[ref]]
                if tree != "SOURCE_ROOT":
                    raise SystemExit("[presto-setup] unexpected source tree %s for %s" % (tree, path))
                full = os.path.normpath(os.path.join(self.project_dir, path))
                if not full.endswith(COMPILED):
                    raise SystemExit("[presto-setup] %s phase lists a non-compiled file %s" % (key, path))
                out.append(full)
            lists[key] = out
        return lists


def write_inventory(state, lists, gen, snapshot):
    text = ["# Generated by presto_setup.py from the Sources phases of the Opera.xcodeproj that\n"
            "# buildproject.py writes in the snapshot. Do not edit.\n"]
    for key in ("FRAMEWORK", "APP", "PLUGINWRAPPER"):
        text.append(cmake_list("PRESTO_%s_SOURCES" % key, lists[key]))
    text.append(cmake_list("PRESTO_GENERATED_FILES", [os.path.join(snapshot, g) for g in gen]))
    changed = write_if_changed(os.path.join(state, "inventory.cmake"), "".join(text))
    summary = {k.lower(): len(v) for k, v in lists.items()}
    for k, v in lists.items():
        summary[k.lower() + "_by_extension"] = {e: sum(1 for s in v if s.endswith(e)) for e in COMPILED}
    summary["generated_files"] = len(gen)
    save_json(os.path.join(state, "inventory-summary.json"), summary)
    return changed


def touch(path):
    with open(path, "a"):
        pass
    os.utime(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("configure", "build-check"))
    ap.add_argument("--canonical", required=True)
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--products", required=True, help="BUILT_PRODUCTS_DIR (operasetup's working directory)")
    ap.add_argument("--product-inputs", required=True, help="port product/ directory (Resources plists)")
    ap.add_argument("--vpx-dir", required=True, help="libvpx build directory (replaces the legacy in-tree tmp)")
    ap.add_argument("--config", required=True)
    ap.add_argument("--force", action="store_true", help="re-run the whole generation chain")
    args = ap.parse_args()
    for a in ("canonical", "snapshot", "state", "products", "product_inputs", "vpx_dir", "config"):
        setattr(args, a, os.path.abspath(getattr(args, a)))
    os.makedirs(args.snapshot, exist_ok=True)
    os.makedirs(args.state, exist_ok=True)
    t0 = time.time()
    tracked = tracked_files(args.canonical)
    changed = sync(args.canonical, args.snapshot, args.state, tracked)
    if overlay_plists(args.product_inputs, args.snapshot):
        changed.add("platforms/mac/Resources/Info.plist")
    setup = Setup(args)
    gen, gen_wrote = setup.generate(set(tracked), changed, args.force)
    lists = setup.inventory()
    inv_changed = write_inventory(args.state, lists, gen, args.snapshot)
    # The legacy build settings of the four targets, from the same project.
    legacy_tmp = os.path.join(args.snapshot, "platforms/mac") + "/../media_backends/libvpx/build/opera/unix/tmp"
    rc, logfile = setup.run("xcode_settings", [setup.python, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                          "xcode_settings.py"),
                                                "--snapshot", args.snapshot,
                                                "--output", os.path.join(args.state, "xcode-settings.cmake"),
                                                "--summary", os.path.join(args.state, "xcode-settings.json"),
                                                "--path-map", legacy_tmp + "=" + args.vpx_dir], cwd=args.state)
    if rc != 0:
        setup.fail("xcode_settings", rc, logfile)
    save_json(os.path.join(args.state, "generator-commands.json"), setup.commands)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=args.canonical, capture_output=True, text=True).stdout.strip()
    mods = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "--", "."] +
                          [":(exclude)" + p.rstrip("/") for p in EXCLUDED_PREFIXES],
                          cwd=args.canonical, capture_output=True, text=True).stdout.splitlines()
    save_json(os.path.join(args.state, "snapshot-identity.json"),
              {"head": head, "tracked_files": len(tracked), "tracked_modifications": mods})
    # The resource stage depends on this stamp: it moves only when a snapshot
    # file or a generated file changed.
    stamp = os.path.join(args.state, "snapshot.stamp")
    if changed or gen_wrote or not os.path.exists(stamp):
        touch(stamp)
    log("%s: %d changed snapshot file(s), steps run: %s, inventory %s (%.1fs)"
        % (args.command, len(changed), ", ".join(setup.ran) or "none",
           "rewritten" if inv_changed else "unchanged", time.time() - t0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
