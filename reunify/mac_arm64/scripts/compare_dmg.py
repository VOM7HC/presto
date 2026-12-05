"""Inventory and compare the legacy and CMake disk images.

  inventory  Mount a DMG read-only (hdiutil attach -readonly -nobrowse) and
             record its complete payload: every path with its type, permission
             bits, size, SHA-256 and symlink target; the Applications link;
             every property list (as JSON); and for every Mach-O image its
             architectures (lipo), file type, minimum OS and SDK, install name,
             linked libraries, rpaths, load command sequence, UUID presence,
             exported symbols, undefined symbols and code signature (Apple
             silicon only runs signed arm64 code; the linker signs ad hoc).
             The DMG's own size, format and SHA-256 are recorded too.
  compare    Compare two inventories. Gating (exit 1): the set of paths, types,
             permission bits, symlink targets, the Applications link, the UDZO
             format, plist values, the arm64-only slice of every Mach-O, file
             types, minimum OS versions (11.0 for the four images the project
             builds; the Info.plist keeps the workflow's 10.13 placeholder,
             which is reported next to them), install names, linked libraries,
             load command sequences, exported symbols, a valid code signature
             wherever the legacy image has one, and the absence of Growl (no
             Growl path in either payload, no Mach-O linking it). Size and SHA-256 differences are
             recorded per file. Language files and zip archives whose only
             difference is the build time they embed are classified as such;
             any other content difference in them is gating. Mach-O images are
             reported with their structure verdict.
"""

import argparse
import hashlib
import json
import os
import plistlib
import re
import stat
import subprocess
import sys
import tempfile
import zipfile

MACHO_MAGICS = {b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe",
                b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}


def run(cmd, check=True):
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if check and p.returncode != 0:
        raise SystemExit("compare_dmg.py: %s failed: %s" % (" ".join(cmd), p.stderr.strip()))
    return p.stdout


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_macho(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) in MACHO_MAGICS
    except OSError:
        return False


def normalized_digest(path):
    """Digest without build-time stamps, for the two kinds of payload file that
    carry one: language files (makelang writes '; Created on <date time>') and
    zip archives (entry timestamps). None for other files."""
    h = hashlib.sha256()
    if path.endswith(".lng"):
        with open(path, "rb") as f:
            for line in f:
                if not re.match(rb"^; Created on \d{4}-\d\d-\d\d \d\d:\d\d", line):
                    h.update(line)
        return h.hexdigest()
    if path.endswith(".zip"):
        try:
            with zipfile.ZipFile(path) as z:
                for i in z.infolist():
                    h.update(("%s %d %08x %d %x %d\n" % (i.filename, i.file_size, i.CRC, i.compress_type,
                                                         i.external_attr, i.compress_size)).encode())
            return h.hexdigest()
        except zipfile.BadZipFile:
            return None
    return None


def macho_info(path):
    info = {"archs": run(["lipo", "-archs", path]).split()}
    lc = run(["otool", "-l", path])
    cmds, minos, sdk, rpaths, uuid = [], None, None, [], False
    cur = None
    for line in lc.splitlines():
        s = line.strip()
        m = re.match(r"^cmd (LC_\w+)", s)
        if m:
            cur = m.group(1)
            cmds.append(cur)
            if cur == "LC_UUID":
                uuid = True
            continue
        if cur in ("LC_BUILD_VERSION", "LC_VERSION_MIN_MACOSX"):
            # LC_BUILD_VERSION (every arm64 image) says "minos"; its tool
            # entries say "version <ld version>". LC_VERSION_MIN_MACOSX (older
            # x86_64 images) says "version".
            m = re.match(r"^(minos|version) (\S+)", s)
            if m and (m.group(1) == "minos" or cur == "LC_VERSION_MIN_MACOSX"):
                minos = m.group(2)
            m = re.match(r"^sdk (\S+)", s)
            if m:
                sdk = m.group(1)
        if cur == "LC_RPATH":
            m = re.match(r"^path (\S+)", s)
            if m:
                rpaths.append(m.group(1))
    info.update({"load_commands": cmds, "minos": minos, "sdk": sdk, "rpaths": rpaths, "uuid": uuid})
    hdr = run(["otool", "-hv", path]).splitlines()
    info["filetype"] = hdr[-1].split()[4] if hdr and len(hdr[-1].split()) > 4 else None
    ident = run(["otool", "-D", path]).splitlines()[1:]
    info["install_name"] = ident[0].strip() if ident else None
    libs = []
    for line in run(["otool", "-L", path]).splitlines()[1:]:
        s = line.strip()
        if s and not s.startswith(path):
            libs.append(s.split(" (")[0])
    if info["install_name"] and libs and libs[0] == info["install_name"]:
        libs = libs[1:]
    info["libraries"] = libs
    info["exports"] = sorted(set(run(["nm", "-gUj", path], check=False).split()))
    info["undefined"] = sorted(set(run(["nm", "-guj", path], check=False).split()))
    sig = subprocess.run(["codesign", "-dv", "--verbose=2", path], capture_output=True, text=True, errors="replace")
    fields = dict(l.split("=", 1) for l in sig.stderr.splitlines() if "=" in l and not l.startswith("Executable="))
    verify = subprocess.run(["codesign", "--verify", "--strict", path], capture_output=True, text=True, errors="replace")
    info["signature"] = {"signed": sig.returncode == 0, "signature": fields.get("Signature"),
                         "flags": fields.get("CodeDirectory v", "").split("flags=")[-1].split(")")[0] + ")"
                         if "flags=" in fields.get("CodeDirectory v", "") else None,
                         "valid": verify.returncode == 0, "verify_message": verify.stderr.strip()[:300]}
    return info


def inventory(dmg, workdir):
    os.makedirs(workdir, exist_ok=True)
    mnt = tempfile.mkdtemp(prefix="mnt-", dir=workdir)
    run(["hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen", "-mountpoint", mnt, dmg])
    try:
        entries = {}
        for root, dirs, files in os.walk(mnt):
            dirs.sort()
            for name in sorted(dirs + files):
                p = os.path.join(root, name)
                rel = os.path.relpath(p, mnt)
                if rel.startswith((".fseventsd", ".Trashes", ".Spotlight-V100")) or rel == ".DS_Store":
                    continue
                st = os.lstat(p)
                e = {"mode": "%o" % stat.S_IMODE(st.st_mode)}
                if stat.S_ISLNK(st.st_mode):
                    e.update(type="link", target=os.readlink(p))
                elif stat.S_ISDIR(st.st_mode):
                    e.update(type="dir")
                else:
                    e.update(type="file", size=st.st_size, sha256=sha256(p))
                    nd = normalized_digest(p)
                    if nd:
                        e["normalized_sha256"] = nd
                    if is_macho(p):
                        e["macho"] = macho_info(p)
                    elif name.endswith(".plist") or name == "growlRegDict" or name.endswith(".growlRegDict"):
                        try:
                            with open(p, "rb") as f:
                                e["plist"] = json.loads(json.dumps(plistlib.load(f), default=str))
                        except Exception as ex:  # not a property list
                            e["plist_error"] = str(ex)
                entries[rel] = e
        vol = {"volume_name": os.path.basename(run(["diskutil", "info", mnt], check=False) and mnt)}
    finally:
        run(["hdiutil", "detach", mnt], check=False)
        try:
            os.rmdir(mnt)
        except OSError:
            pass
    imageinfo = run(["hdiutil", "imageinfo", dmg], check=False)
    fmt = re.search(r"^Format: (\S+)", imageinfo, re.M)
    return {"dmg": os.path.abspath(dmg), "dmg_size": os.path.getsize(dmg), "dmg_sha256": sha256(dmg),
            "format": fmt.group(1) if fmt else None, "entries": entries}


ARCH = "arm64"
# The images the legacy project builds (OperaApp, OperaFramework, PluginWrapper64,
# and the launcher copy buildresources.pl puts into Update.app): their load
# commands must carry the ARM64 deployment target of mainproject.xcconfig.
BUILT_IMAGES = ("Opera.app/Contents/MacOS/Opera",
                "Opera.app/Contents/Frameworks/Opera.framework/Versions/A/Opera",
                "Opera.app/Contents/Resources/pluginwrapper/PluginWrapper64.app/Contents/MacOS/PluginWrapper64",
                "Opera.app/Contents/Resources/Update.app/Contents/MacOS/Update")
BUILT_MINOS = "11.0"
INFO_PLIST = "Opera.app/Contents/Info.plist"
GATED_MACHO = ("archs", "filetype", "minos", "install_name", "libraries", "rpaths", "load_commands", "exports")


def compare(a, b):
    ea, eb = a["entries"], b["entries"]
    problems, files, totals = [], [], {"identical": 0, "different": 0}
    only_a = sorted(set(ea) - set(eb))
    only_b = sorted(set(eb) - set(ea))
    for p in only_a:
        problems.append("only in legacy: " + p)
    for p in only_b:
        problems.append("only in cmake: " + p)
    app_link = (ea.get("Applications"), eb.get("Applications"))
    for side, e in zip(("legacy", "cmake"), app_link):
        if not e or e.get("type") != "link" or e.get("target") != "/Applications":
            problems.append("%s: Applications is not a symlink to /Applications (%s)" % (side, e))
    machos = 0
    for p in sorted(set(ea) & set(eb)):
        x, y = ea[p], eb[p]
        if x["type"] != y["type"]:
            problems.append("%s: type %s vs %s" % (p, x["type"], y["type"]))
            continue
        if x["mode"] != y["mode"]:
            problems.append("%s: mode %s vs %s" % (p, x["mode"], y["mode"]))
        if x["type"] == "link" and x["target"] != y["target"]:
            problems.append("%s: link target %s vs %s" % (p, x["target"], y["target"]))
        if x["type"] != "file":
            continue
        rec = {"path": p, "legacy_size": x["size"], "cmake_size": y["size"],
               "size_delta": y["size"] - x["size"], "identical": x["sha256"] == y["sha256"]}
        if rec["identical"]:
            totals["identical"] += 1
        else:
            totals["different"] += 1
            rec["legacy_sha256"], rec["cmake_sha256"] = x["sha256"], y["sha256"]
            if x.get("normalized_sha256") and x.get("normalized_sha256") == y.get("normalized_sha256"):
                rec["class"] = "build timestamp only (makelang date line or zip entry times)"
            elif x.get("normalized_sha256"):
                rec["class"] = "content"
                problems.append("%s: content differs beyond build timestamps" % p)
        if "plist" in x or "plist" in y:
            if x.get("plist") != y.get("plist"):
                problems.append("%s: property list values differ" % p)
                rec["plist_equal"] = False
            else:
                rec["plist_equal"] = True
        if "macho" in x or "macho" in y:
            machos += 1
            mx, my = x.get("macho"), y.get("macho")
            if not mx or not my:
                problems.append("%s: Mach-O on one side only" % p)
                continue
            for side, m in (("legacy", mx), ("cmake", my)):
                if m["archs"] != [ARCH]:
                    problems.append("%s (%s): architectures %s, expected %s only" % (p, side, m["archs"], ARCH))
            for key in GATED_MACHO:
                if mx[key] != my[key]:
                    detail = "%s: Mach-O %s differs" % (p, key)
                    if key == "exports":
                        detail += " (%d legacy-only, %d cmake-only)" % (len(set(mx[key]) - set(my[key])),
                                                                         len(set(my[key]) - set(mx[key])))
                    else:
                        detail += ": %s vs %s" % (mx[key], my[key])
                    problems.append(detail)
            if any("Growl" in lib for lib in mx["libraries"] + my["libraries"]):
                problems.append("%s: links Growl (Intel-only)" % p)
            sx, sy = mx.get("signature", {}), my.get("signature", {})
            if sx.get("valid") and not sy.get("valid"):
                problems.append("%s: code signature valid in legacy, not in cmake (%s)" % (p, sy.get("verify_message")))
            if (sx.get("signature"), sx.get("flags")) != (sy.get("signature"), sy.get("flags")):
                problems.append("%s: code signature kind differs: %s vs %s" % (p, (sx.get("signature"), sx.get("flags")),
                                                                              (sy.get("signature"), sy.get("flags"))))
            rec["signature"] = [sx, sy]
            rec["macho_equal"] = all(mx[k] == my[k] for k in GATED_MACHO)
            rec["undefined_equal"] = mx["undefined"] == my["undefined"]
            rec["sdk"] = [mx["sdk"], my["sdk"]]
            rec["minos"] = [mx["minos"], my["minos"]]
        files.append(rec)
    for side, inv in (("legacy", a), ("cmake", b)):
        if inv.get("format") != "UDZO":
            problems.append("%s: disk image format %s, expected UDZO" % (side, inv.get("format")))
        growl = [p for p in inv["entries"] if "growl" in p.lower()]
        if growl:
            problems.append("%s: Growl is Intel-only but the payload has %s" % (side, growl[:3]))
        for p in BUILT_IMAGES:
            m = inv["entries"].get(p, {}).get("macho")
            if not m or m.get("minos") != BUILT_MINOS:
                problems.append("%s: %s minimum OS %s, expected %s" % (side, p, m and m.get("minos"), BUILT_MINOS))
    deployment = {side: {"info_plist_LSMinimumSystemVersion":
                         inv["entries"].get(INFO_PLIST, {}).get("plist", {}).get("LSMinimumSystemVersion"),
                         "built_image_minos": {p: inv["entries"].get(p, {}).get("macho", {}).get("minos") for p in BUILT_IMAGES},
                         "other_macho_minos": sorted({e["macho"]["minos"] for k, e in inv["entries"].items()
                                                      if "macho" in e and k not in BUILT_IMAGES and e["macho"]["minos"]})}
                  for side, inv in (("legacy", a), ("cmake", b))}
    summary = {
        "deployment": deployment,
        "legacy_dmg": {"path": a["dmg"], "size": a["dmg_size"], "sha256": a["dmg_sha256"], "format": a["format"]},
        "cmake_dmg": {"path": b["dmg"], "size": b["dmg_size"], "sha256": b["dmg_sha256"], "format": b["format"]},
        "dmg_size_delta": b["dmg_size"] - a["dmg_size"],
        "entries": [len(ea), len(eb)],
        "regular_files": sum(1 for e in ea.values() if e["type"] == "file"),
        "symlinks": sum(1 for e in ea.values() if e["type"] == "link"),
        "macho_images": machos,
        "files_identical": totals["identical"], "files_different": totals["different"],
        "problems": problems,
    }
    return summary, files


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("inventory")
    i.add_argument("--dmg", required=True)
    i.add_argument("--workdir", required=True)
    i.add_argument("--output", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--legacy", required=True)
    c.add_argument("--cmake", required=True)
    c.add_argument("--output", required=True)
    args = ap.parse_args()
    if args.cmd == "inventory":
        inv = inventory(args.dmg, args.workdir)
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        json.dump(inv, open(args.output, "w"), indent=1, sort_keys=True)
        print("%s: %d entries, %d bytes, sha256 %s" % (args.dmg, len(inv["entries"]), inv["dmg_size"], inv["dmg_sha256"]))
        return 0
    a, b = json.load(open(args.legacy)), json.load(open(args.cmake))
    summary, files = compare(a, b)
    json.dump({"summary": summary, "files": files}, open(args.output, "w"), indent=1)
    s = summary
    print("legacy DMG %d bytes sha256 %s" % (s["legacy_dmg"]["size"], s["legacy_dmg"]["sha256"]))
    print("cmake  DMG %d bytes sha256 %s (delta %+d)" % (s["cmake_dmg"]["size"], s["cmake_dmg"]["sha256"], s["dmg_size_delta"]))
    print("entries %d / %d, regular files %d, symlinks %d, Mach-O images %d"
          % (s["entries"][0], s["entries"][1], s["regular_files"], s["symlinks"], s["macho_images"]))
    print("files byte-identical %d, different %d" % (s["files_identical"], s["files_different"]))
    for side in ("legacy", "cmake"):
        d = s["deployment"][side]
        print("%s: Info.plist LSMinimumSystemVersion %s (workflow placeholder); built images minos %s; other Mach-O minos %s"
              % (side, d["info_plist_LSMinimumSystemVersion"], sorted(set(d["built_image_minos"].values()), key=str),
                 d["other_macho_minos"]))
    stamp_only = [f for f in files if f.get("class", "").startswith("build timestamp")]
    print("  of which build timestamp only: %d (.lng date line, zip entry times)" % len(stamp_only))
    for f in files:
        if not f["identical"] and f not in stamp_only:
            print("  differs: %s (%d -> %d, %+d)%s%s" % (f["path"], f["legacy_size"], f["cmake_size"], f["size_delta"],
                  "" if "macho_equal" not in f else ", Mach-O structure %s" % ("equal" if f["macho_equal"] else "DIFFERENT"),
                  "" if "plist_equal" not in f else ", plist values %s" % ("equal" if f["plist_equal"] else "DIFFERENT")))
    for p in s["problems"]:
        print("PROBLEM: " + p)
    print("verdict: %s" % ("PASS" if not s["problems"] else "FAIL"))
    return 1 if s["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
