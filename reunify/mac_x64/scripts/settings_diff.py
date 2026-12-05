"""Compare the evaluated Xcode build settings of the legacy and CMake targets.

Runs (or reads) ``xcodebuild -showBuildSettings`` for OperaFramework, OperaApp,
PluginWrapper64 and Update in both projects, replaces the workspace roots with
placeholders and reports every setting whose value differs. Settings that only
name a project, a CMake-owned intermediate directory or a temporary file are
listed separately as expected differences. Exits 1 if an unexpected
difference remains.
"""

import argparse
import json
import os
import re
import shlex
import subprocess
import sys

TARGETS = ("OperaFramework", "OperaApp", "PluginWrapper64", "Update")
LEGACY_ARGS = ["-configuration", "Release", "ARCHS=x86_64", "ONLY_ACTIVE_ARCH=YES",
               "CODE_SIGNING_ALLOWED=NO", "CODE_SIGNING_REQUIRED=NO"]
# Settings that name the project, its files or Xcode's per-project
# intermediate locations. The CMake project is a different .xcodeproj in a
# different build tree, so these differ by construction.
LOCATION_SETTINGS = re.compile(
    r"^(PROJECT|PROJECT_NAME|PROJECT_GUID|WORKSPACE_DIR|PROJECT_FILE_PATH|PROJECT_DIR|SRCROOT|SOURCE_ROOT|PROJECT_DERIVED_FILE_DIR|"
    r"PROJECT_TEMP_DIR|PROJECT_TEMP_ROOT|OBJROOT|SYMROOT|CONFIGURATION_TEMP_DIR|TARGET_TEMP_DIR|TEMP_DIR|"
    r"TEMP_FILES_DIR|TEMP_FILE_DIR|TEMP_ROOT|DERIVED_FILE_DIR|DERIVED_FILES_DIR|DERIVED_SOURCES_DIR|"
    r"OBJECT_FILE_DIR|OBJECT_FILE_DIR_normal|CLASS_FILE_DIR|PER_ARCH_OBJECT_FILE_DIR|"
    r"SHARED_DERIVED_FILE_DIR|SHARED_PRECOMPS_DIR|CACHE_ROOT|LOCROOT|LOCSYMROOT|BUILD_DIR|BUILD_ROOT|"
    r"PRECOMPS_INCLUDE_HEADERS_FROM_BUILT_PRODUCTS_DIR|INSTALL_ROOT|INSTALL_DIR|DSTROOT|"
    r"PROCESSED_INFOPLIST_PATH|LINK_FILE_LIST_normal_x86_64|LD_DEPENDENCY_INFO_FILE|"
    r"EAGER_LINKING_INTERMEDIATE_TBD_DIR|EAGER_LINKING_INTERMEDIATE_TBD_PATH|"
    r"ENTITLEMENTS_DESTINATION|SCAN_ALL_SOURCE_FILES_FOR_INCLUDES|HEADERMAP_INCLUDES_PROJECT_HEADERS|"
    r"LOCALIZATION_EXPORT_SUPPORTED|TARGETNAME|TARGET_NAME|PRODUCT_SETTINGS_PATH|"
    r"BUILT_PRODUCTS_DIR_FOR_IDE|CCHROOT|DEVELOPMENT_LANGUAGE|SCRIPT_INPUT_FILE_COUNT|"
    r"SCRIPT_OUTPUT_FILE_COUNT|ENABLE_USER_SCRIPT_SANDBOXING)$")


# Settings that differ but take part in no build command here: obsolete or
# Swift-only settings, the versioning string (VERSIONING_SYSTEM is unset), the
# build environment's PATH, and PRESTO_LINK_PHASE, the port's spelling of the
# legacy Frameworks build phases (see cmake/products.cmake).
INERT_SETTINGS = {
    "SWIFT_COMPILATION_MODE": "Swift only; the targets have no Swift sources",
    "VERSION_INFO_STRING": "names the project; only used when VERSIONING_SYSTEM is set (it is not)",
    "PATH": "the build environment's PATH",
    "PRESTO_LINK_PHASE": "the legacy Frameworks build phase entries, appended to OTHER_LDFLAGS[arch=x86_64]",
    "EXCLUDED_SOURCE_FILE_NAMES": "Update only: skips the Update-CMakeForceLinker.c CMake adds to a target "
                                  "without sources, so Update compiles and links nothing, as in the legacy project",
}
# Per-target inert differences.
TARGET_INERT_SETTINGS = {
    ("OperaFramework", "INFOPLIST_PATH"):
        "emptied for the framework, which has no Info.plist (INFOPLIST_FILE is unset); it only fed the "
        "$(TARGET_BUILD_DIR)/$(INFOPLIST_PATH) input CMake 4 gives the POST_BUILD phase, which made Xcode 16 "
        "create an empty Versions/A/Resources (see cmake/products.cmake)",
}


def tokens(value):
    try:
        return shlex.split(value) if value is not None else []
    except ValueError:
        return value.split()


def show(project_dir, project, target, extra):
    out = subprocess.run(["xcodebuild", "-project", project, "-target", target, "-showBuildSettings"] + extra,
                         cwd=project_dir, capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit("settings_diff.py: xcodebuild -showBuildSettings failed for %s:\n%s" % (target, out.stderr))
    return out.stdout


def parse(text, roots):
    settings = {}
    in_block = False
    for line in text.splitlines():
        if line.startswith("Build settings for action"):
            in_block = True
            continue
        if not in_block:
            continue
        m = re.match(r"^    ([A-Za-z0-9_]+) = (.*)$", line)
        if m:
            v = m.group(2)
            for old, new in roots:
                v = v.replace(old, new)
            settings[m.group(1)] = v
    # Per-target intermediate directories: <OBJROOT>/<project>.build/Release/<target>.build
    # (legacy) and <OBJROOT>/<target>.build/Release (CMake).
    return settings


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--legacy-root", required=True, help="legacy checkout")
    ap.add_argument("--legacy-settings", help="directory with legacy <target>.txt (otherwise queried)")
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--workspace-build", required=True, help="out/release/build")
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    lroot = os.path.realpath(args.legacy_root)
    snap = os.path.realpath(args.snapshot)
    build = os.path.realpath(args.workspace_build)
    product = os.path.join(build, "product")
    roots_legacy = [(lroot + "/output/Release", "<PRODUCTS>"), (lroot + "/build", "<OBJROOT>"),
                    (lroot + "/platforms/media_backends/libvpx/build/opera/unix/tmp", "<VPX>"),
                    (lroot + "/platforms/mac/../media_backends/libvpx/build/opera/unix/tmp", "<VPX>"),
                    (lroot, "<ROOT>")]
    roots_cmake = [(build + "/products/Release", "<PRODUCTS>"), (product + "/build", "<OBJROOT>"),
                   (build + "/libvpx", "<VPX>"), (snap, "<ROOT>")]
    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    report = {}
    status = 0
    lines = []
    for t in TARGETS:
        if args.legacy_settings:
            ltext = open(os.path.join(args.legacy_settings, t + ".txt")).read()
        else:
            ltext = show(os.path.join(lroot, "platforms/mac"), "Opera.xcodeproj", t, LEGACY_ARGS)
        ctext = show(product, "presto_mac_x64_product.xcodeproj", t, ["-configuration", "Release"])
        open(os.path.join(os.path.dirname(args.output), "cmake-%s.txt" % t), "w").write(ctext)
        L, C = parse(ltext, roots_legacy), parse(ctext, roots_cmake)
        ltmp = "<OBJROOT>/Opera.build/Release/%s.build" % t
        ctmp = "<OBJROOT>/%s.build/Release" % t
        L = {k: v.replace(ltmp, "<TARGET_TEMP>") for k, v in L.items()}
        C = {k: v.replace(ctmp, "<TARGET_TEMP>") for k, v in C.items()}
        # GCC_PREFIX_HEADER is relative to the legacy project directory; the
        # port gives the same file as <snapshot>/platforms/mac/<relative path>.
        if "GCC_PREFIX_HEADER" in L and not L["GCC_PREFIX_HEADER"].startswith(("/", "<")):
            L["GCC_PREFIX_HEADER"] = "<ROOT>/platforms/mac/" + L["GCC_PREFIX_HEADER"]
        diffs, expected, inert, whitespace = {}, {}, {}, []
        for k in sorted(set(L) | set(C)):
            if L.get(k) == C.get(k):
                continue
            entry = {"legacy": L.get(k), "cmake": C.get(k)}
            if tokens(L.get(k)) == tokens(C.get(k)):
                whitespace.append(k)
            elif LOCATION_SETTINGS.match(k):
                expected[k] = entry
            elif k in INERT_SETTINGS or (t, k) in TARGET_INERT_SETTINGS:
                entry["reason"] = INERT_SETTINGS.get(k) or TARGET_INERT_SETTINGS[(t, k)]
                inert[k] = entry
            else:
                diffs[k] = entry
        equal = sum(1 for k in L if L.get(k) == C.get(k))
        report[t] = {"settings": len(L), "equal": equal, "equal_after_whitespace": whitespace,
                     "unexpected": diffs, "location": expected, "inert": inert}
        lines.append("%s: %d legacy settings, %d equal, %d equal up to whitespace, %d unexpected, %d location, %d inert"
                     % (t, len(L), equal, len(whitespace), len(diffs), len(expected), len(inert)))
        for k, e in inert.items():
            lines.append("  inert %s: %s" % (k, e["reason"]))
        for k, e in diffs.items():
            lines.append("  %s\n    legacy: %s\n    cmake:  %s" % (k, e["legacy"], e["cmake"]))
        if diffs:
            status = 1
    json.dump(report, open(args.output, "w"), indent=1, sort_keys=True)
    print("\n".join(lines))
    return status


if __name__ == "__main__":
    sys.exit(main())
