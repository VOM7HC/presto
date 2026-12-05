"""Compare the compiler, librarian, linker, resource compiler and MIDL command
lines of the legacy MSBuild Windows ARM64 build and the CMake build.

MSBuild's file tracker records the exact command line of every CL, Lib, Link
and RC invocation in <IntDir>/<project>.tlog/*.command.1.tlog. Both builds run
these tools through MSBuild, so the records are directly comparable after path
normalization:

  <SRC>  the legacy worktree root or the CMake source snapshot
  <INT>  a project's intermediate directory
  <BIN>  the directory of linked outputs
  output options (/Fo /Fd /Fp /OUT /PDB /MAP /IMPLIB /LTCGOUT /fo) keep only
  their file name, because the two layouts differ by design

Every differing command is then checked against the differences that the
Visual Studio generator introduces (see README.md); "summary_status" reports
whether any difference falls outside them.

  python cmdlines.py --legacy-root C:\\pw\\a64\\leg --cmake-build out/release/build \\
      --snapshot out/release/source --output evidence/commandlines.json
"""

import argparse
import json
import os
import re
from collections import Counter
from pathlib import Path

LEGACY_PROJECT_DIRS = {
    "Opera": "platforms/windows", "plugin_wrapper": "platforms/windows", "OperaMAPI": "platforms/windows",
    "IDL_files": "platforms/windows", "desktop_starter": "platforms/windows/desktop_starter",
    "libvpx": "platforms/media_backends/libvpx/build/opera/msvc2010",
    "autoupdate_checker": "adjunct/autoupdate/autoupdate_checker",
    "tinyxml": "adjunct/autoupdate/autoupdate_checker/platforms/universal_adaptation_layer/tinyxml",
}
LEGACY_INTDIR_NAMES = {"opera": "Opera", "idlfiles": "IDL_files", "operamapi": "OperaMAPI",
                       "plugin_wrapper": "plugin_wrapper", "desktop_starter": "desktop_starter",
                       "libvpx": "libvpx", "autoupdate_checker": "autoupdate_checker",
                       "tinyxml": "tinyxml"}
# MIDL runs as custom commands in the CMake build, so it is compared from the
# detailed logs (LOGGED_TOOLS) instead of the Midl tracking log. Release|ARM64
# has no Yasm or MASM steps.
TOOLS = {"cl": "CL", "link": "Link", "lib": "Lib", "rc": "RC"}
OUTPUT_OPTIONS = ("/FO", "/FD", "/FP", "/OUT:", "/PDB:", "/MAP:", "/IMPLIB:", "/LTCGOUT:")


def read_tlog(path):
    data = path.read_bytes()
    text = data.decode("utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else data.decode("utf-8", "replace")
    entries = []
    current = None
    for line in text.splitlines():
        line = line.lstrip("\ufeff")
        if line.startswith("^"):
            current = [line[1:].split("|"), []]
            entries.append(current)
        elif current is not None and line.strip():
            current[1].append(line)
    return [(inputs, " ".join(cmd)) for inputs, cmd in entries]


def tokenize(cmd):
    tokens, cur, quoted = [], "", False
    for ch in cmd:
        if ch == '"':
            quoted = not quoted
            cur += ch
        elif ch == " " and not quoted:
            if cur:
                tokens.append(cur)
            cur = ""
        else:
            cur += ch
    if cur:
        tokens.append(cur)
    return tokens


class Normalizer:
    def __init__(self, roots, ints, bins, project_dir, extra=()):
        self.roots = [os.path.normcase(os.path.normpath(r)) for r in roots]
        self.ints = [os.path.normcase(os.path.normpath(r)) for r in ints]
        self.bins = [os.path.normcase(os.path.normpath(r)) for r in bins]
        self.extra = [(os.path.normcase(os.path.normpath(a)), b) for a, b in extra]
        self.project_dir = project_dir

    def path(self, value):
        raw = value.strip('"')
        if not raw:
            return raw
        if not re.match(r"^[A-Za-z]:[\\/]", raw):
            raw = os.path.join(self.project_dir, raw)
        trailing = raw.endswith(("\\", "/"))
        p = os.path.normcase(os.path.normpath(raw))
        for prefix, token in ([(i, "<INT>") for i in self.ints] + [(b, "<BIN>") for b in self.bins] +
                              [(r, "<SRC>") for r in self.roots] + self.extra):
            if p == prefix or p.startswith(prefix + os.sep):
                p = token + p[len(prefix):]
                break
        p = p.replace("\\", "/").upper()
        return p + "/" if trailing and not p.endswith("/") else p

    def looks_like_path(self, tok):
        t = tok.strip('"')
        # Bare file names (KERNEL32.LIB) stay as they are: the tools search for them.
        return bool(re.match(r"^[A-Za-z]:[\\/]", t) or "\\" in t or "/" in t)

    def command(self, cmd):
        out = []
        raw = tokenize(cmd)
        joined = []
        i = 0
        while i < len(raw):
            if raw[i] in ("/D", "-D") and i + 1 < len(raw):
                joined.append("/D" + raw[i + 1].strip('"').replace('\\"', '"'))
                i += 2
                continue
            joined.append(raw[i])
            i += 1
        for tok in joined:
            if tok.startswith("/D") and not tok.upper().startswith(("/DEF:", "/DEBUG", "/DLL", "/DYNAMICBASE")):
                out.append(tok)
                continue
            up = tok.upper()
            hit = next((o for o in OUTPUT_OPTIONS if up.startswith(o)), None)
            if hit:
                name = self.path(tok[len(hit):]).rstrip("/").rsplit("/", 1)[-1]
                out.append(hit + name)
            elif up.startswith(("/I", "/LIBPATH:", "/DEF:")) and len(tok) > 2 and not up.startswith(("/IMPLIB", "/INCREMENTAL")):
                opt = "/LIBPATH:" if up.startswith("/LIBPATH:") else "/DEF:" if up.startswith("/DEF:") else "/I"
                out.append(opt + self.path(tok[len(opt):]))
            elif self.looks_like_path(tok) and not tok.startswith("/"):
                out.append(self.path(tok))
            else:
                out.append(tok.replace('\\"', '"'))
        return out


def collect(base, normalizer_for, project_of):
    records = {}
    for tlog in sorted(Path(base).rglob("*.command.*.tlog")):
        if "selftest" in str(tlog).lower():
            continue
        tool = tlog.name.split(".", 1)[0].lower()
        if tool not in TOOLS:
            continue
        project = project_of(tlog)
        if project is None:
            continue
        norm = normalizer_for(project)
        for inputs, cmd in read_tlog(tlog):
            if tool in ("link", "lib"):
                outs = [t for t in norm.command(cmd) if t.startswith("/OUT:")]
                key = outs[0][5:] if outs else "?"
            else:
                key = norm.path(inputs[0])
            records[(project, TOOLS[tool], key)] = norm.command(cmd)
    return records


# Tools that MSBuild runs outside the tracked CL/Link/Lib/RC tasks: their
# command lines are compared from detailed text logs (a replayed binary log).
LOGGED_TOOLS = {"midl.exe": ".idl"}


def logged_commands(log_path):
    found = {}
    if not log_path:
        return found
    for line in Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines():
        low = line.lower()
        if "tracker.exe" in low or "task parameter" in low or "commandlinetemplate" in low:
            continue
        for exe, ext in LOGGED_TOOLS.items():
            idx = low.find(exe)
            if idx < 0:
                continue
            toks = tokenize(line[idx + len(exe):].lstrip('" '))
            norm = []
            i = 0
            while i < len(toks):
                t = toks[i].strip('"')
                if t.lower() in ("/out", "/h", "/iid", "/proxy", "/target", "-o") and i + 1 < len(toks):
                    t = t + toks[i + 1].strip('"')
                    i += 1
                i += 1
                low_t = t.lower()
                # Paths: keep only the last component (layouts differ by design).
                if "\\" in t or "/" in t[2:] or re.match(r"^[a-z]:", low_t[2:] if low_t.startswith(("/i", "-i")) else low_t):
                    head = t[:2] if low_t.startswith(("/i", "-i", "-o", "/fo", "/ta")) else ""
                    if low_t.startswith(("/fo", "/ta")):
                        head = t[:3]
                    body = os.path.normpath(t[len(head):]).replace("\\", "/").rstrip("/")
                    t = head + "<PATH>/" + body.rsplit("/", 1)[-1]
                norm.append(t.replace('""', '"').upper())
            inputs = [t for t in norm if t.lower().endswith(ext)]
            key = (exe, inputs[-1].rsplit("/", 1)[-1] if inputs else "?")
            found.setdefault(key, norm)
            break
    return found


LIB_TOKEN = re.compile(r"^[A-Z0-9_]+\.LIB$")


def generator_difference(label, a, b, only_a, only_b):
    """Why a legacy/CMake command difference is one the Visual Studio generator
    introduces (README.md, "remaining differences"), or None."""
    tool = label.split(" ")[1]
    sa = set(a)
    if tool == "CL":
        # CMAKE_INTDIR on every compile; the character-set definitions repeated.
        extra = [t for t in only_b if not t.startswith("/DCMAKE_INTDIR=")]
        if not only_a and all(t in ("/DUNICODE", "/D_UNICODE", "/D_MBCS") and t in sa for t in extra):
            return "CMAKE_INTDIR and repeated character-set definitions"
    if tool == "RC":
        # The generator hands the C/C++ definitions to the resource compiler.
        if not only_a and all(t.startswith("/D") for t in only_b):
            return "C/C++ definitions passed to RC (.res files compared separately)"
    if tool == "Link":
        sb = set(b)
        rest_a, rest_b = [], []
        for t in only_a:
            if t.startswith("/LIBPATH:") and t in sb:
                continue  # a repeated legacy /LIBPATH that CMake lists once
            if t == "/LIBPATH:<BIN>" and any(x.startswith("<BIN>/") for x in sb):
                continue  # searched for a project library that CMake links by path
            if LIB_TOKEN.match(t) and ("<BIN>/" + t) in sb:
                continue  # a project library that CMake links by path
            if t.endswith(".OBJ") and t.lower() in sb:
                continue  # nothrownew.obj spelled in lower case, moved to the end
            rest_a.append(t)
        for t in only_b:
            if LIB_TOKEN.match(t) and t in sa:
                continue  # an import library repeated after a static library (CMP0156 OLD)
            if t.startswith("<BIN>/") and t[6:] in sa:
                continue
            if t.endswith(".obj") and t.upper() in sa:
                continue
            if t.startswith("/LIBPATH:") and t.endswith("/RELEASE") and t[:-8] in sa:
                continue  # the $(Configuration) variant of a link directory
            if t == "/INCREMENTAL:NO" and "/LTCG" in sa:
                continue  # update checker: the legacy LTCG link is not incremental either
            rest_b.append(t)
        if not rest_a and not rest_b:
            return "library repetition and placement, link directory variants"
    return None


def compare(legacy, cmake):
    result = {"identical": [], "reordered": [], "different": [], "legacy_only": [], "cmake_only": []}
    for key in sorted(set(legacy) | set(cmake)):
        label = "%s %s %s" % key
        if key not in cmake:
            result["legacy_only"].append(label)
            continue
        if key not in legacy:
            result["cmake_only"].append(label)
            continue
        a, b = legacy[key], cmake[key]
        if a == b:
            result["identical"].append(label)
        elif Counter(a) == Counter(b):
            result["reordered"].append(label)
        else:
            ca, cb = Counter(a), Counter(b)
            only_a, only_b = sorted((ca - cb).elements()), sorted((cb - ca).elements())
            result["different"].append({"command": label, "legacy_only": only_a, "cmake_only": only_b,
                                        "generator_difference": generator_difference(label, a, b, only_a, only_b)})
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--legacy-root", required=True)
    p.add_argument("--cmake-build", required=True)
    p.add_argument("--snapshot", required=True)
    p.add_argument("--vcpkg-root", default=r"C:\dev\vcpkg")
    p.add_argument("--legacy-log", help="detailed text log of the legacy build (for MIDL)")
    p.add_argument("--cmake-log", help="detailed text log of the CMake build")
    p.add_argument("--output", required=True)
    args = p.parse_args()
    leg = os.path.abspath(args.legacy_root)
    build = os.path.abspath(args.cmake_build)
    snap = os.path.abspath(args.snapshot)
    vcpkg = [(os.path.join(args.vcpkg_root, "installed", "arm64-windows-static"), "<VCPKG>")]

    def legacy_project(tlog):
        return LEGACY_INTDIR_NAMES.get(tlog.parent.parent.name.lower())

    def legacy_norm(project):
        ints = [os.path.join(leg, "VS_Output_ARM64", "Release", "temp", project.lower() if project == "Opera" else project),
                os.path.join(leg, "VS_Output_ARM64", "Release", "temp", "idlfiles"),
                os.path.join(leg, LEGACY_PROJECT_DIRS[project], "Release", "ARM64", project),
                os.path.join(leg, "adjunct", "autoupdate", "autoupdate_checker", "Output", project)]
        bins = [os.path.join(leg, "VS_Output_ARM64", "Release"),
                os.path.join(leg, LEGACY_PROJECT_DIRS["libvpx"], "Release", "ARM64"),
                os.path.join(leg, "adjunct", "autoupdate", "autoupdate_checker", "Output", "ARM64"),
                os.path.join(leg, "adjunct", "autoupdate", "autoupdate_checker", "Output")]
        return Normalizer([leg], ints, bins, os.path.join(leg, LEGACY_PROJECT_DIRS[project]), vcpkg)

    def cmake_project(tlog):
        d = tlog.parent.parent
        return d.parent.name[:-4] if d.parent.name.endswith(".dir") else None

    def cmake_norm(project):
        ints = [os.path.join(build, project + ".dir", "Release")]
        bins = [os.path.join(build, "bin", "Release"), os.path.join(build, "Release"),
                os.path.join(build, "autoupdate_lib", "Release")]
        return Normalizer([snap], ints, bins, build, vcpkg)

    legacy = collect(leg, legacy_norm, legacy_project)
    cmake = collect(build, cmake_norm, cmake_project)
    for (exe, name), toks in logged_commands(args.legacy_log).items():
        legacy[(exe.split(".")[0], "CMD", name)] = toks
    for (exe, name), toks in logged_commands(args.cmake_log).items():
        cmake[(exe.split(".")[0], "CMD", name)] = toks
    result = compare(legacy, cmake)
    by_tool = {}
    for status in ("identical", "reordered", "different", "legacy_only", "cmake_only"):
        for item in result[status]:
            label = item["command"] if isinstance(item, dict) else item
            project, tool = label.split(" ")[:2]
            by_tool.setdefault("%s %s" % (project, tool), Counter())[status] += 1
    summary = {k: dict(v) for k, v in sorted(by_tool.items())}
    # Group the differing tokens so that a systematic difference reads as one line.
    patterns = Counter()
    for d in result["different"]:
        patterns[(" ".join(d["legacy_only"]), " ".join(d["cmake_only"]))] += 1
    undocumented = [d["command"] for d in result["different"] if not d["generator_difference"]]
    summary_status = {"unmatched": len(result["legacy_only"]) + len(result["cmake_only"]),
                      "undocumented_differences": len(undocumented),
                      "switches_match": not undocumented and not result["legacy_only"] and not result["cmake_only"],
                      "undocumented": undocumented[:50]}
    out = {"legacy_root": leg, "cmake_build": build, "snapshot": snap, "summary": summary,
           "summary_status": summary_status,
           "difference_patterns": [{"count": n, "legacy_only": a, "cmake_only": b} for (a, b), n in patterns.most_common()],
           "details": result}
    Path(args.output).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    for k, v in summary.items():
        print("%-32s %s" % (k, dict(v)))
    print("summary status:", json.dumps(summary_status))
    print("difference patterns:")
    for d in out["difference_patterns"][:40]:
        print("  %4d  -[%s]  +[%s]" % (d["count"], d["legacy_only"][:300], d["cmake_only"][:300]))


if __name__ == "__main__":
    main()
