"""Translate the legacy Xcode build settings into CMake target properties.

The legacy project that buildproject.py writes in the snapshot attaches an
xcconfig file to the project and to every target, and adds a few settings of
its own (the OperaFramework framework search paths). This script reads that
project (``plutil -convert json``) and the xcconfig files it references, and
writes one ``XCODE_ATTRIBUTE_<setting>`` property per Release setting for the
CMake targets of the same names, so the CMake-generated Xcode project evaluates
the same settings:

  project xcconfig < project settings < target xcconfig < target settings
  < the legacy job's command line (ARCHS=<arch> ONLY_ACTIVE_ARCH=YES
    CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO)

``$(inherited)`` in an unconditional setting is resolved against the lower
levels. A conditional setting (``NAME[arch=arm64]``, ``NAME[arch=x86_64]``) is kept with its
``$(inherited)``, which requires the unconditional setting to live at the same
(target xcconfig) level, as in the legacy files. ``$(PROJECT_DIR)``,
``$(SRCROOT)`` and ``$(SOURCE_ROOT)`` become the snapshot's ``platforms/mac``
(the legacy project directory) and project-relative paths (GCC_PREFIX_HEADER)
are anchored there. A setting the legacy targets leave unset is written as
``""``, which Xcode reads as unset. An explicitly empty xcconfig value is
written as ``$(PRESTO_EMPTY)`` (an
undefined setting): Xcode reads an empty string in a .pbxproj as unset, unlike an
empty xcconfig assignment. OBJROOT and SYMROOT are left to CMake: the port's build
tree replaces ``build/`` and ``output/``. ``--path-map`` moves in-tree build
outputs the settings point at (libvpx's tmp directory) into the build tree.
"""

import argparse
import json
import os
import re
import subprocess
import sys

TARGETS = ("OperaFramework", "OperaApp", "PluginWrapper64", "Update")
COMMAND_LINE = {"ONLY_ACTIVE_ARCH": "YES", "CODE_SIGNING_ALLOWED": "NO",
                "CODE_SIGNING_REQUIRED": "NO"}
CMAKE_OWNED = ("OBJROOT", "SYMROOT", "PRODUCT_NAME")
# Settings the legacy targets leave at Xcode's defaults but CMake's Xcode
# generator sets at target level (or derives from the project's development
# region "en" instead of the legacy "English"). They get the legacy values back.
LEGACY_DEFAULTS = {"ALWAYS_SEARCH_USER_PATHS": "YES", "COMBINE_HIDPI_IMAGES": "NO",
                   "GCC_INLINES_ARE_PRIVATE_EXTERN": "YES", "GCC_SYMBOLS_PRIVATE_EXTERN": "YES",
                   "USE_HEADERMAP": "YES", "DEVELOPMENT_LANGUAGE": "English", "INFOPLIST_FILE": "",
                   "INSTALL_PATH": "", "OTHER_LDFLAGS": ""}
PROJECT_RELATIVE_PATHS = ("GCC_PREFIX_HEADER",)
_ASSIGN = re.compile(r"^\s*([A-Za-z0-9_]+(?:\[[^\]]*\])*)\s*=\s*(.*?)\s*;?\s*$")


def parse_xcconfig(path, out=None):
    out = {} if out is None else out
    for raw in open(path, encoding="utf-8"):
        if raw.lstrip().startswith("//"):
            continue
        line = re.split(r"\s//", raw, 1)[0].rstrip()
        if not line.strip():
            continue
        m = re.match(r'^\s*#include\s+"([^"]+)"', line)
        if m:
            parse_xcconfig(os.path.join(os.path.dirname(path), m.group(1)), out)
            continue
        if line.lstrip().startswith("#"):
            continue  # comment lines in the legacy files use '#'
        m = _ASSIGN.match(line)
        if not m:
            raise SystemExit("xcode_settings.py: cannot parse %s: %r" % (path, raw))
        out[m.group(1)] = m.group(2).rstrip(";").rstrip()
    return out


def as_string(value):
    if isinstance(value, list):
        return " ".join(value)
    return value


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--summary", required=True)
    ap.add_argument("--path-map", action="append", default=[], metavar="OLD=NEW",
                    help="replace a legacy in-tree output path (after variable substitution)")
    ap.add_argument("--arch", choices=("x86_64", "arm64"), required=True)
    args = ap.parse_args()
    path_map = [m.split("=", 1) for m in args.path_map]
    project_dir = os.path.join(os.path.abspath(args.snapshot), "platforms/mac")
    pbxproj = os.path.join(project_dir, "Opera.xcodeproj/project.pbxproj")
    data = json.loads(subprocess.run(["plutil", "-convert", "json", "-o", "-", pbxproj],
                                     check=True, capture_output=True).stdout)
    objs = data["objects"]
    root = objs[data["rootObject"]]

    def release(list_id):
        for cid in objs[list_id]["buildConfigurations"]:
            c = objs[cid]
            if c["name"] == "Release":
                ref = c.get("baseConfigurationReference")
                xc = os.path.normpath(os.path.join(project_dir, objs[ref]["path"])) if ref else None
                return xc, {k: as_string(v) for k, v in c.get("buildSettings", {}).items()}
        raise SystemExit("xcode_settings.py: no Release configuration in " + list_id)

    proj_xc, proj_settings = release(root["buildConfigurationList"])
    levels_base = [parse_xcconfig(proj_xc) if proj_xc else {}, proj_settings]
    by_name = {objs[t]["name"]: objs[t] for t in root["targets"] if t in objs}

    def subst(v):
        for var in ("$(PROJECT_DIR)", "$(SRCROOT)", "$(SOURCE_ROOT)"):
            v = v.replace(var, project_dir)
        return v

    out_lines = ["# Generated by xcode_settings.py from the snapshot's legacy Opera.xcodeproj and xcconfigs. Do not edit.\n"]
    summary = {}
    for name in TARGETS:
        t = by_name[name]
        xc, settings = release(t["buildConfigurationList"])
        levels = [dict(LEGACY_DEFAULTS)] + levels_base + [parse_xcconfig(xc) if xc else {}, settings, dict(COMMAND_LINE, ARCHS=args.arch)]
        flat, cond, origin = {}, {}, {}
        for li, level in enumerate(levels):
            for key, value in level.items():
                if "[" in key:
                    base = key.split("[", 1)[0]
                    if "$(inherited)" in value and base not in level:
                        raise SystemExit("xcode_settings.py: %s in %s inherits across levels" % (key, name))
                    cond[key] = value
                    continue
                prev = flat.get(key, "")
                flat[key] = value.replace("$(inherited)", prev)
                origin[key] = li
        result = {}
        for key, value in list(flat.items()) + list(cond.items()):
            if key in CMAKE_OWNED:
                continue
            value = subst(value)
            for old, new in path_map:
                value = value.replace(old, new)
            if key in PROJECT_RELATIVE_PATHS and value and not value.startswith(("/", "$(")):
                value = project_dir + "/" + value
            if value == "" and origin.get(key) != 0:
                # An empty value in a .pbxproj reads as "unset" (OPTIMIZATION_CFLAGS
                # would fall back to Xcode's -O0); a reference to an undefined
                # setting evaluates to the empty value an xcconfig assignment gives.
                # Settings the legacy targets leave unset (LEGACY_DEFAULTS with "")
                # stay "": Xcode 16 treats an assigned INFOPLIST_FILE, even one that
                # evaluates empty, as a reason to create the framework's Resources.
                value = "$(PRESTO_EMPTY)"
            result[key] = value
        summary[name] = {"xcconfig": os.path.relpath(xc, project_dir) if xc else None, "settings": result}
        for key in sorted(result):
            v = result[key].replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace(";", "\\;")
            out_lines.append('set_property(TARGET %s PROPERTY "XCODE_ATTRIBUTE_%s" "%s")\n' % (name, key, v))
    summary["project_xcconfig"] = os.path.relpath(proj_xc, project_dir) if proj_xc else None
    text = "".join(out_lines)
    old = open(args.output).read() if os.path.exists(args.output) else None
    if old != text:
        with open(args.output, "w") as f:
            f.write(text)
    text = json.dumps(summary, indent=1, sort_keys=True) + "\n"
    old = open(args.summary).read() if os.path.exists(args.summary) else None
    if old != text:  # an unchanged build rewrites nothing
        with open(args.summary, "w") as f:
            f.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
