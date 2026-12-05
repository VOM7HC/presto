"""Inventory and compare two Opera Next Debian packages (review gate 2).

  compare_deb.py inventory --deb X.deb --workdir W --output X.json
  compare_deb.py compare --legacy L.json --cmake C.json --output R.json [--baseline B.json]

inventory  extracts the control archive and payload with dpkg-deb and records
           for every payload entry the relative path, type, mode, owner, size,
           SHA-256 and link target, plus for ELF files the class, machine,
           type, NEEDED, SONAME, RPATH/RUNPATH, defined and undefined dynamic
           symbols, symbol version requirements and section sizes.
compare    checks control metadata (Package, Version, Architecture arm64,
           Depends and the rest), payload paths, entry types, modes, owners,
           link targets, ELF machine 183 (AArch64) in every packaged ELF file
           of both packages, binary interfaces, and
           records every size and SHA-256 difference. A baseline inventory
           (for example a second clean build of the same product) classifies
           which hash differences the legacy build itself does not reproduce.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw).stdout


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def section_hashes(path):
    """SHA-256 of each allocated or note section's file bytes (ELF64 LE)."""
    import struct
    data = open(path, "rb").read()
    if data[4] != 2 or data[5] != 1:
        return {}
    shoff, = struct.unpack_from("<Q", data, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 0x3A)
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shentsize) for i in range(shnum)]
    strtab = sections[shstrndx]
    names = data[strtab[4]:strtab[4] + strtab[5]]
    out = {}
    for sh in sections:
        name = names[sh[0]:names.index(b"\0", sh[0])].decode()
        sh_type, offset, size = sh[1], sh[4], sh[5]
        if not name or sh_type == 8:  # SHT_NOBITS (.bss)
            continue
        out[name] = hashlib.sha256(data[offset:offset + size]).hexdigest()
    return out


def elf_info(path):
    hdr = run(["readelf", "-h", "-W", path])
    info = {}
    for key, field in (("class", "Class"), ("machine", "Machine"), ("type", "Type")):
        m = re.search(r"^\s*%s:\s*(.*)$" % field, hdr, re.M)
        info[key] = m.group(1).strip() if m else None
    with open(path, "rb") as f:
        head = f.read(20)
    info["e_machine"] = int.from_bytes(head[18:20], "little")
    dyn = run(["readelf", "-d", "-W", path])
    info["needed"] = re.findall(r"\(NEEDED\)\s+Shared library: \[(.*?)\]", dyn)
    info["soname"] = re.findall(r"\(SONAME\)\s+Library soname: \[(.*?)\]", dyn)
    info["rpath"] = re.findall(r"\((?:RPATH|RUNPATH)\)\s+Library r(?:un)?path: \[(.*?)\]", dyn)
    flags = re.findall(r"\((FLAGS(?:_1)?)\)\s+(.*)", dyn)
    info["dynamic_flags"] = [" ".join(f) for f in flags]
    syms = run(["readelf", "--dyn-syms", "-W", path])
    defined, undefined = set(), set()
    for line in syms.splitlines():
        parts = line.split()
        if len(parts) < 8 or not parts[0].endswith(":"):
            continue
        _num, _val, _size, typ, bind, vis, ndx, name = parts[:8]
        if not name or bind == "LOCAL":
            continue
        entry = "%s %s %s" % (name, typ, bind)
        (undefined if ndx == "UND" else defined).add(entry)
    info["dynamic_defined"] = sorted(defined)
    info["dynamic_undefined"] = sorted(undefined)
    ver = run(["readelf", "-V", "-W", path])
    info["version_needs"] = sorted(set(re.findall(r"Name: (\S+)\s+Flags: \S+\s+Version: \d+", ver)))
    secs = {}
    for line in run(["readelf", "-S", "-W", path]).splitlines():
        m = re.match(r"\s*\[\s*\d+\]\s+(\S+)\s+(\S+)\s+[0-9a-f]+\s+[0-9a-f]+\s+([0-9a-f]+)", line)
        if m and m.group(1) != "NULL":
            secs[m.group(1)] = int(m.group(3), 16)
    info["sections"] = secs
    info["section_sha256"] = section_hashes(path)
    info["has_debug_info"] = any(s.startswith(".debug") for s in secs)
    return info


def inventory(deb, workdir):
    deb = os.path.abspath(deb)
    if os.path.lexists(workdir):
        shutil.rmtree(workdir)
    payload = os.path.join(workdir, "payload")
    control_dir = os.path.join(workdir, "control")
    os.makedirs(payload)
    run(["dpkg-deb", "-x", deb, payload])
    run(["dpkg-deb", "-e", deb, control_dir])
    fields = {}
    current = None
    for line in run(["dpkg-deb", "-f", deb]).splitlines():
        if line[:1] in (" ", "\t") and current:
            fields[current] += "\n" + line
        elif ":" in line:
            current, value = line.split(":", 1)
            fields[current] = value.strip()
    listing = {}
    for line in run(["dpkg-deb", "-c", deb]).splitlines():
        # -rwxr-xr-x root/root   38454232 2026-11-30 07:44 ./usr/lib/opera-next/opera-next
        m = re.match(r"^(\S+)\s+(\S+)\s+(\d+)\s+\S+\s+\S+\s+\./(.*?)(?: -> (.*))?$", line)
        if not m:
            continue
        perms, owner, size, path, link = m.groups()
        path = path.rstrip("/")
        if not path:
            continue
        listing[path] = {"perms": perms, "owner": owner, "size_listed": int(size), "link": link}
    entries = {}
    for path, meta in sorted(listing.items()):
        full = os.path.join(payload, path)
        kind = {"d": "dir", "l": "symlink", "-": "file"}.get(meta["perms"][0], meta["perms"][0])
        e = {"type": kind, "perms": meta["perms"], "owner": meta["owner"]}
        if kind == "symlink":
            e["target"] = os.readlink(full)
        elif kind == "file":
            e["size"] = os.path.getsize(full)
            e["sha256"] = sha256(full)
            with open(full, "rb") as f:
                magic = f.read(4)
            if magic == b"\x7fELF":
                e["elf"] = elf_info(full)
        entries[path] = e
    control_files = {}
    for name in sorted(os.listdir(control_dir)):
        p = os.path.join(control_dir, name)
        control_files[name] = {"size": os.path.getsize(p), "sha256": sha256(p),
                               "mode": oct(os.stat(p).st_mode & 0o777)}
    return {"deb": deb, "workdir": os.path.abspath(workdir), "deb_size": os.path.getsize(deb), "deb_sha256": sha256(deb),
            "control": fields, "control_files": control_files, "entries": entries,
            "counts": {k: sum(1 for e in entries.values() if e["type"] == k) for k in ("file", "dir", "symlink")}}


def section_bytes(path, wanted):
    import struct
    data = open(path, "rb").read()
    shoff, = struct.unpack_from("<Q", data, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 0x3A)
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shentsize) for i in range(shnum)]
    names = data[sections[shstrndx][4]:sections[shstrndx][4] + sections[shstrndx][5]]
    for sh in sections:
        if names[sh[0]:names.index(b"\0", sh[0])].decode() == wanted:
            return data[sh[4]:sh[4] + sh[5]]
    return None


def classify_difference(path, a_root, b_root, a_entry, b_entry, build_roots=()):
    """Explain a SHA-256 difference between two payload files, if the
    contents agree once a known volatile field is ignored."""
    import gzip
    import zipfile
    pa, pb = os.path.join(a_root, path), os.path.join(b_root, path)
    if path.endswith(".zip"):
        def members(p):
            with zipfile.ZipFile(p) as z:
                return [(i.filename, i.CRC, i.file_size, i.compress_type, i.external_attr) for i in z.infolist()]
        return "zip member timestamps only" if members(pa) == members(pb) else None
    if path.endswith(".gz"):
        da, db = gzip.open(pa).read(), gzip.open(pb).read()
        if da == db:
            return "gzip header timestamp only"
        # Paxage writes the packaging time into the Debian changelogs.
        sig = re.compile(rb"^( -- .*>  )\w{3}, \d+ \w+ \d{4} \d\d:\d\d:\d\d [+-]\d{4}$", re.M)
        if sig.sub(rb"\1DATE", da) == sig.sub(rb"\1DATE", db):
            return "changelog packaging date (and gzip header) only"
        return None
    if path.endswith(".lng"):
        strip = lambda p: re.sub(rb"^; Created on [^\n]*\n", b"", open(p, "rb").read(), count=1, flags=re.M)
        return "makelang 'Created on' timestamp only" if strip(pa) == strip(pb) else None
    if "elf" in a_entry and "elf" in b_entry:
        ha, hb = a_entry["elf"]["section_sha256"], b_entry["elf"]["section_sha256"]
        diff = sorted(s for s in set(ha) | set(hb) if ha.get(s) != hb.get(s))
        if diff == [".note.gnu.build-id"]:
            return "GNU build ID only (the linker hashes the unstripped image, whose debug info holds build paths)"
        if set(diff) == {".note.gnu.build-id", ".rodata"} and len(build_roots) == 2:
            ra, rb = section_bytes(pa, ".rodata"), section_bytes(pb, ".rodata")
            ka, kb = [r.encode() for r in build_roots]
            if len(ka) == len(kb) and ra.count(ka) and ra.replace(ka, b"<ROOT>") == rb.replace(kb, b"<ROOT>"):
                return ("build path strings in .rodata only (%d x %s vs %s, same length) and GNU build ID"
                        % (ra.count(ka), build_roots[0], build_roots[1]))
    return None


def compare(leg, cm, baseline=None, build_roots=()):
    r = {"checks": {}, "notes": []}
    ok = True

    def check(name, passed, detail=None):
        nonlocal ok
        r["checks"][name] = {"pass": bool(passed)}
        if detail is not None:
            r["checks"][name]["detail"] = detail
        ok &= bool(passed)

    lc, cc = leg["control"], cm["control"]
    check("architecture_arm64", lc.get("Architecture") == "arm64" and cc.get("Architecture") == "arm64",
          [lc.get("Architecture"), cc.get("Architecture")])
    check("package_and_version", (lc.get("Package"), lc.get("Version")) == (cc.get("Package"), cc.get("Version")),
          [[lc.get("Package"), lc.get("Version")], [cc.get("Package"), cc.get("Version")]])
    check("depends_equal", lc.get("Depends") == cc.get("Depends"), {"legacy": lc.get("Depends"), "cmake": cc.get("Depends")})
    other = {k: [lc.get(k), cc.get(k)] for k in sorted(set(lc) | set(cc)) if lc.get(k) != cc.get(k)}
    check("control_fields_equal_except_installed_size", set(other) <= {"Installed-Size"}, other)
    r["control_files"] = {k: [leg["control_files"].get(k), cm["control_files"].get(k)]
                          for k in sorted(set(leg["control_files"]) | set(cm["control_files"]))}
    cf_names = set(leg["control_files"]) == set(cm["control_files"])
    cf_diff = [k for k in leg["control_files"] if k in cm["control_files"] and k != "md5sums"
               and leg["control_files"][k]["sha256"] != cm["control_files"][k]["sha256"]]
    check("control_scripts_equal", cf_names and not cf_diff, cf_diff)

    le, ce = leg["entries"], cm["entries"]
    check("payload_paths_equal", set(le) == set(ce),
          {"only_legacy": sorted(set(le) - set(ce)), "only_cmake": sorted(set(ce) - set(le))})
    check("entry_counts", leg["counts"] == cm["counts"], [leg["counts"], cm["counts"]])
    common = sorted(set(le) & set(ce))
    check("relative_paths", all(not p.startswith("/") and ".." not in p.split("/") for p in common))
    check("types_equal", all(le[p]["type"] == ce[p]["type"] for p in common),
          [p for p in common if le[p]["type"] != ce[p]["type"]])
    check("modes_equal", all(le[p]["perms"] == ce[p]["perms"] for p in common),
          [[p, le[p]["perms"], ce[p]["perms"]] for p in common if le[p]["perms"] != ce[p]["perms"]])
    check("owners_equal", all(le[p]["owner"] == ce[p]["owner"] for p in common),
          [p for p in common if le[p]["owner"] != ce[p]["owner"]])
    links = [p for p in common if le[p]["type"] == "symlink"]
    check("symlink_targets_equal", all(le[p]["target"] == ce[p]["target"] for p in links),
          {p: [le[p]["target"], ce[p]["target"]] for p in links})

    elfs = [p for p in common if "elf" in le[p] or "elf" in ce[p]]
    r["elf_files"] = elfs
    check("elf_set_equal", all("elf" in le[p] and "elf" in ce[p] for p in elfs), elfs)
    # Every ELF file in each package, not only the ones both packages share:
    # EM_AARCH64 (183), 64-bit class.
    machines = {"legacy": {p: e["elf"]["e_machine"] for p, e in le.items() if "elf" in e},
                "cmake": {p: e["elf"]["e_machine"] for p, e in ce.items() if "elf" in e}}
    check("elf_machine_aarch64_all", all(machines[k] and all(m == 183 for m in machines[k].values()) for k in machines),
          machines)
    classes = {k: {p: e["elf"]["class"] for p, e in d.items() if "elf" in e} for k, d in (("legacy", le), ("cmake", ce))}
    check("elf_class_64_all", all(c == "ELF64" for d in classes.values() for c in d.values()), classes)
    iface = {}
    for p in elfs:
        a, b = le[p].get("elf"), ce[p].get("elf")
        if not a or not b:
            continue
        d = {}
        for key in ("class", "type", "needed", "soname", "rpath", "dynamic_flags", "version_needs"):
            if a[key] != b[key]:
                d[key] = [a[key], b[key]]
        for key in ("dynamic_defined", "dynamic_undefined"):
            sa, sb = set(a[key]), set(b[key])
            if sa != sb:
                d[key] = {"only_legacy": sorted(sa - sb), "only_cmake": sorted(sb - sa)}
        sections = sorted(set(a["sections"]) | set(b["sections"]))
        d_sections = {s: [a["sections"].get(s), b["sections"].get(s)] for s in sections
                      if a["sections"].get(s) != b["sections"].get(s)}
        ha, hb = a.get("section_sha256", {}), b.get("section_sha256", {})
        content = sorted(s for s in set(ha) | set(hb) if ha.get(s) != hb.get(s))
        iface[p] = {"interface_differences": {k: v for k, v in d.items()},
                    "sections_with_different_bytes": content,
                    "section_size_differences": d_sections,
                    "dynamic_symbols": [len(a["dynamic_defined"]), len(a["dynamic_undefined"])],
                    "debug_info": [a["has_debug_info"], b["has_debug_info"]]}
    r["elf"] = iface
    check("elf_interfaces_equal", all(not v["interface_differences"] for v in iface.values()),
          {p: v["interface_differences"] for p, v in iface.items() if v["interface_differences"]})

    files = [p for p in common if le[p]["type"] == "file"]
    size_diff = {p: [le[p]["size"], ce[p]["size"], ce[p]["size"] - le[p]["size"]] for p in files if le[p]["size"] != ce[p]["size"]}
    hash_diff = sorted(p for p in files if le[p]["sha256"] != ce[p]["sha256"])
    explained = {}
    for p in hash_diff:
        why = classify_difference(p, os.path.join(leg["workdir"], "payload"), os.path.join(cm["workdir"], "payload"),
                                  le[p], ce[p], build_roots)
        explained[p] = why
    r["files"] = {"regular_files": len(files), "same_size": len(files) - len(size_diff),
                  "hash_difference_explanations": explained,
                  "unexplained_hash_differences": sorted(p for p, w in explained.items() if not w),
                  "same_sha256": len(files) - len(hash_diff), "size_differences": size_diff,
                  "sha256_differences": hash_diff}
    r["package"] = {"legacy": [leg["deb_size"], leg["deb_sha256"]], "cmake": [cm["deb_size"], cm["deb_sha256"]],
                    "size_delta": cm["deb_size"] - leg["deb_size"],
                    "installed_size": [lc.get("Installed-Size"), cc.get("Installed-Size")],
                    "payload_bytes": [sum(le[p]["size"] for p in files), sum(ce[p]["size"] for p in files)]}
    if baseline:
        be = baseline["entries"]
        r["baseline"] = {"deb": baseline["deb"],
                         "hash_differs_from_baseline_too": sorted(
                             p for p in hash_diff if p in be and be[p].get("sha256") != le[p]["sha256"]),
                         "hash_differs_only_against_cmake": sorted(
                             p for p in hash_diff if p in be and be[p].get("sha256") == le[p]["sha256"])}
    r["verdict"] = "pass" if ok else "fail"
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("inventory")
    a.add_argument("--deb", required=True)
    a.add_argument("--workdir", required=True)
    a.add_argument("--output", required=True)
    b = sub.add_parser("compare")
    b.add_argument("--legacy", required=True)
    b.add_argument("--cmake", required=True)
    b.add_argument("--baseline")
    b.add_argument("--build-roots", nargs=2, metavar=("LEGACY_ROOT", "CMAKE_ROOT"),
                   help="source roots whose path strings the binaries embed (libvpx __FILE__)")
    b.add_argument("--output", required=True)
    args = ap.parse_args()
    if args.cmd == "inventory":
        inv = inventory(args.deb, args.workdir)
        os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
        json.dump(inv, open(args.output, "w"), indent=1, sort_keys=True)
        print("%s: %d bytes, %s, %s" % (args.deb, inv["deb_size"], inv["counts"],
                                        {p: e["elf"]["machine"] for p, e in inv["entries"].items() if "elf" in e}))
        return 0
    leg, cm = json.load(open(args.legacy)), json.load(open(args.cmake))
    base = json.load(open(args.baseline)) if args.baseline else None
    r = compare(leg, cm, base, tuple(args.build_roots or ()))
    json.dump(r, open(args.output, "w"), indent=1, sort_keys=True)
    for name, c in r["checks"].items():
        print("%-45s %s" % (name, "PASS" if c["pass"] else "FAIL  %s" % json.dumps(c.get("detail"))[:400]))
    f = r["files"]
    print("regular files %d: same size %d, same sha256 %d" % (f["regular_files"], f["same_size"], f["same_sha256"]))
    import collections
    for why, n in collections.Counter(w or "UNEXPLAINED" for w in f["hash_difference_explanations"].values()).items():
        print("  sha256 differences: %3d  %s" % (n, why))
    for p in f["unexplained_hash_differences"]:
        print("  unexplained: %s %s" % (p, r["elf"].get(p, {}).get("sections_with_different_bytes", "")))
    print("package bytes legacy %d cmake %d (delta %+d)" % (r["package"]["legacy"][0], r["package"]["cmake"][0], r["package"]["size_delta"]))
    for p, d in sorted(f["size_differences"].items()):
        print("  size %-55s %10d %10d %+d" % (p, d[0], d[1], d[2]))
    print("verdict: " + r["verdict"])
    return 0 if r["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
