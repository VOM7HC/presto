"""Inventory and compare staged Windows Release trees.

For every staged file the inventory records the relative path, type, size and
SHA-256. PE files also get machine type, PE header fields, section sizes and
section digests, the CodeView debug record, the imported DLLs and functions,
and the named exports. ZIP files get their entries (name, size, CRC) and a
`7z t` integrity check. Language files are also hashed with their
"; Created on" lines removed.

The comparison classifies every path:
  identical          same SHA-256
  lng-timestamp      differs only in the makelang "; Created on" line
  zip-same-entries   same entry names, sizes and CRCs (archive metadata differs)
  pe-*               PE files: see the per-file section and interface results
  different          anything else (unexplained)

  python compare.py inventory --tree DIR --output inv.json [--sevenzip 7z.exe]
  python compare.py diff --a legacy=inv1.json --b cmake=inv2.json --output diff.json
"""

import argparse
import hashlib
import json
import re
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

MACHINES = {0x8664: "x64", 0xAA64: "arm64", 0x14C: "x86"}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- PE parsing

class PE:
    def __init__(self, data):
        self.data = data
        if data[:2] != b"MZ":
            raise ValueError("no MZ header")
        off = struct.unpack_from("<I", data, 0x3C)[0]
        if data[off:off + 4] != b"PE\0\0":
            raise ValueError("no PE signature")
        (self.machine, nsec, self.timestamp, _, _, opt_size, self.characteristics) = struct.unpack_from("<HHIIIHH", data, off + 4)
        opt = off + 24
        self.magic = struct.unpack_from("<H", data, opt)[0]
        if self.magic != 0x20B:
            raise ValueError("not PE32+")
        self.linker = "%d.%d" % (data[opt + 2], data[opt + 3])
        self.size_of_code, self.size_of_init, self.size_of_uninit, self.entry = struct.unpack_from("<IIII", data, opt + 4)
        self.image_base = struct.unpack_from("<Q", data, opt + 24)[0]
        self.section_alignment, self.file_alignment = struct.unpack_from("<II", data, opt + 32)
        self.os_version = "%d.%d" % struct.unpack_from("<HH", data, opt + 40)
        self.subsystem_version = "%d.%d" % struct.unpack_from("<HH", data, opt + 48)
        self.size_of_image, self.size_of_headers, self.checksum, self.subsystem, self.dll_characteristics = \
            struct.unpack_from("<IIIHH", data, opt + 56)
        nrva = struct.unpack_from("<I", data, opt + 108)[0]
        self.dirs = [struct.unpack_from("<II", data, opt + 112 + 8 * i) for i in range(min(nrva, 16))]
        sec = opt + opt_size
        self.sections = []
        for i in range(nsec):
            name, vsize, va, rsize, rptr = struct.unpack_from("<8sIIII", data, sec + 40 * i)
            chars = struct.unpack_from("<I", data, sec + 40 * i + 36)[0]
            self.sections.append({"name": name.rstrip(b"\0").decode("ascii", "replace"), "virtual_size": vsize,
                                  "virtual_address": va, "raw_size": rsize, "raw_pointer": rptr,
                                  "characteristics": chars})

    def rva_to_off(self, rva):
        for s in self.sections:
            if s["virtual_address"] <= rva < s["virtual_address"] + max(s["virtual_size"], s["raw_size"]):
                return rva - s["virtual_address"] + s["raw_pointer"]
        return None

    def cstr(self, off):
        end = self.data.index(b"\0", off)
        return self.data[off:end].decode("ascii", "replace")

    def imports(self):
        rva, size = self.dirs[1] if len(self.dirs) > 1 else (0, 0)
        result = {}
        if not rva:
            return result
        off = self.rva_to_off(rva)
        while True:
            ilt, _, _, name_rva, iat = struct.unpack_from("<IIIII", self.data, off)
            if not name_rva:
                break
            dll = self.cstr(self.rva_to_off(name_rva))
            funcs = []
            thunk = self.rva_to_off(ilt or iat)
            while thunk is not None:
                v = struct.unpack_from("<Q", self.data, thunk)[0]
                if not v:
                    break
                if v & (1 << 63):
                    funcs.append("#%d" % (v & 0xFFFF))
                else:
                    funcs.append(self.cstr(self.rva_to_off(v & 0x7FFFFFFF) + 2))
                thunk += 8
            result[dll.lower()] = sorted(funcs)
            off += 20
        return result

    def exports(self):
        rva, size = self.dirs[0] if self.dirs else (0, 0)
        if not rva:
            return []
        off = self.rva_to_off(rva)
        (_, _, _, _, _, base, nfuncs, nnames, funcs_rva, names_rva, ords_rva) = struct.unpack_from("<IIHHIIIIIII", self.data, off)
        names = []
        for i in range(nnames):
            name_rva = struct.unpack_from("<I", self.data, self.rva_to_off(names_rva) + 4 * i)[0]
            ordinal = struct.unpack_from("<H", self.data, self.rva_to_off(ords_rva) + 2 * i)[0] + base
            names.append("%s@%d" % (self.cstr(self.rva_to_off(name_rva)), ordinal))
        return sorted(names) + ["(%d functions)" % nfuncs]

    def codeview(self):
        rva, size = self.dirs[6] if len(self.dirs) > 6 else (0, 0)
        if not rva:
            return None
        off = self.rva_to_off(rva)
        for i in range(size // 28):
            typ, sz, _, ptr = struct.unpack_from("<IIII", self.data, off + 28 * i + 12)
            if typ == 2 and self.data[ptr:ptr + 4] == b"RSDS":
                guid = self.data[ptr + 4:ptr + 20].hex()
                age = struct.unpack_from("<I", self.data, ptr + 20)[0]
                path = self.data[ptr + 24:ptr + sz].split(b"\0")[0].decode("ascii", "replace")
                return {"guid": guid, "age": age, "pdb": path}
        return None

    def describe(self):
        secs = []
        for s in self.sections:
            raw = self.data[s["raw_pointer"]:s["raw_pointer"] + s["raw_size"]]
            secs.append({"name": s["name"], "virtual_size": s["virtual_size"], "raw_size": s["raw_size"],
                         "sha256": sha256(raw)})
        return {"machine": MACHINES.get(self.machine, hex(self.machine)), "machine_code": "0x%04X" % self.machine,
                "timestamp": self.timestamp, "characteristics": "0x%04X" % self.characteristics,
                "linker": self.linker, "subsystem": self.subsystem, "os_version": self.os_version,
                "subsystem_version": self.subsystem_version, "dll_characteristics": "0x%04X" % self.dll_characteristics,
                "image_base": "0x%X" % self.image_base, "entry_point": "0x%X" % self.entry,
                "size_of_code": self.size_of_code, "size_of_initialized_data": self.size_of_init,
                "size_of_image": self.size_of_image, "checksum": "0x%08X" % self.checksum,
                "sections": secs, "codeview": self.codeview(), "imports": self.imports(), "exports": self.exports()}


# ------------------------------------------------------------------ inventory

LNG_STAMP = re.compile(rb"^; Created on .*$", re.M)


def inventory(tree, sevenzip):
    tree = Path(tree)
    files = {}
    for p in sorted(tree.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(tree).as_posix()
        data = p.read_bytes()
        entry = {"size": len(data), "sha256": sha256(data), "kind": "file"}
        if data[:2] == b"MZ":
            try:
                entry["pe"] = PE(data).describe()
                entry["kind"] = "pe"
            except (ValueError, struct.error) as e:
                entry["pe_error"] = str(e)
        elif rel.lower().endswith(".zip"):
            entry["kind"] = "zip"
            with zipfile.ZipFile(p) as z:
                infos = z.infolist()
                entry["zip_entries"] = len(infos)
                entry["zip_digest"] = sha256("\n".join("%s %d %08x" % (i.filename, i.file_size, i.CRC)
                                                       for i in sorted(infos, key=lambda i: i.filename)).encode())
                entry["zip_python_test"] = z.testzip() is None
            if sevenzip:
                r = subprocess.run([sevenzip, "t", str(p)], capture_output=True, text=True)
                entry["7z_test_exit"] = r.returncode
                entry["7z_test_ok"] = r.returncode == 0 and "Everything is Ok" in r.stdout
        elif rel.lower().endswith(".lng"):
            entry["kind"] = "lng"
            entry["sha256_without_created_on"] = sha256(LNG_STAMP.sub(b"", data))
        files[rel] = entry
    return {"tree": str(tree), "files": len(files), "bytes": sum(f["size"] for f in files.values()),
            "inventory": files}


# ----------------------------------------------------------------- comparison

def compare_pe(a, b):
    pa, pb = a["pe"], b["pe"]
    res = {"machine": [pa["machine_code"], pb["machine_code"]],
           "size": [a["size"], b["size"]], "size_delta": b["size"] - a["size"]}
    for field in ("size_of_code", "size_of_initialized_data", "size_of_image", "linker", "subsystem",
                  "os_version", "subsystem_version", "dll_characteristics", "image_base", "characteristics"):
        if pa[field] != pb[field]:
            res.setdefault("header_differences", {})[field] = [pa[field], pb[field]]
    sa = {s["name"]: s for s in pa["sections"]}
    sb = {s["name"]: s for s in pb["sections"]}
    secs = {}
    for name in list(sa) + [n for n in sb if n not in sa]:
        x, y = sa.get(name), sb.get(name)
        if not x or not y:
            secs[name] = "only in " + ("b" if not x else "a")
            continue
        secs[name] = {"virtual_size": [x["virtual_size"], y["virtual_size"]],
                      "virtual_size_delta": y["virtual_size"] - x["virtual_size"],
                      "bytes_equal": x["sha256"] == y["sha256"]}
    res["sections"] = secs
    res["section_names_equal"] = [s["name"] for s in pa["sections"]] == [s["name"] for s in pb["sections"]]
    res["imports_equal"] = pa["imports"] == pb["imports"]
    res["import_dlls_equal"] = sorted(pa["imports"]) == sorted(pb["imports"])
    if not res["imports_equal"]:
        res["import_differences"] = {dll: {"only_a": sorted(set(pa["imports"].get(dll, [])) - set(pb["imports"].get(dll, []))),
                                           "only_b": sorted(set(pb["imports"].get(dll, [])) - set(pa["imports"].get(dll, [])))}
                                     for dll in sorted(set(pa["imports"]) | set(pb["imports"]))
                                     if pa["imports"].get(dll) != pb["imports"].get(dll)}
    res["exports_equal"] = pa["exports"] == pb["exports"]
    if not res["exports_equal"]:
        res["export_differences"] = {"only_a": sorted(set(pa["exports"]) - set(pb["exports"])),
                                     "only_b": sorted(set(pb["exports"]) - set(pa["exports"]))}
    res["codeview"] = [pa["codeview"], pb["codeview"]]
    return res


def classify(a, b):
    if a["sha256"] == b["sha256"]:
        return "identical", None
    if a["kind"] == "lng" and b["kind"] == "lng" and a["sha256_without_created_on"] == b["sha256_without_created_on"]:
        return "lng-timestamp", None
    if a["kind"] == "zip" and b["kind"] == "zip" and a["zip_digest"] == b["zip_digest"]:
        return "zip-same-entries", None
    if a["kind"] == "pe" and b["kind"] == "pe":
        detail = compare_pe(a, b)
        interfaces = detail["imports_equal"] and detail["exports_equal"] and detail["machine"][0] == detail["machine"][1]
        if not interfaces:
            return "pe-interface-different", detail
        if a["size"] == b["size"]:
            return "pe-same-size-interfaces", detail
        return "pe-size-different-interfaces-equal", detail
    return "different", None


def diff(a_label, a, b_label, b):
    ia, ib = a["inventory"], b["inventory"]
    only_a = sorted(set(ia) - set(ib))
    only_b = sorted(set(ib) - set(ia))
    # Paths that differ only in letter case
    lower_a = {p.lower(): p for p in only_a}
    case_only = [[lower_a[p.lower()], p] for p in only_b if p.lower() in lower_a]
    results, counts = {}, {}
    for rel in sorted(set(ia) & set(ib)):
        status, detail = classify(ia[rel], ib[rel])
        counts[status] = counts.get(status, 0) + 1
        if status != "identical":
            results[rel] = {"status": status, "size": [ia[rel]["size"], ib[rel]["size"]]}
            if detail:
                results[rel]["pe"] = detail
    zips = {rel: {a_label: {k: ia[rel].get(k) for k in ("zip_entries", "zip_python_test", "7z_test_ok")},
                  b_label: {k: ib[rel].get(k) for k in ("zip_entries", "zip_python_test", "7z_test_ok")}}
            for rel in sorted(set(ia) & set(ib)) if ia[rel]["kind"] == "zip"}
    machines = {lbl: sorted({f["pe"]["machine_code"] for f in inv["inventory"].values() if f["kind"] == "pe"})
                for lbl, inv in ((a_label, a), (b_label, b))}
    pe_counts = {lbl: sum(1 for f in inv["inventory"].values() if f["kind"] == "pe") for lbl, inv in ((a_label, a), (b_label, b))}
    same_size = sum(1 for rel in set(ia) & set(ib) if ia[rel]["size"] == ib[rel]["size"])
    return {"a": a_label, "b": b_label,
            "files": {a_label: a["files"], b_label: b["files"]},
            "bytes": {a_label: a["bytes"], b_label: b["bytes"]},
            "paths_equal": not only_a and not only_b,
            "only_in_" + a_label: only_a, "only_in_" + b_label: only_b, "case_only_path_differences": case_only,
            "same_size_files": same_size, "status_counts": counts,
            "pe_files": pe_counts, "pe_machines": machines, "zips": zips,
            "differences": results}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("inventory")
    pi.add_argument("--tree", required=True)
    pi.add_argument("--output", required=True)
    pi.add_argument("--sevenzip")
    pd = sub.add_parser("diff")
    pd.add_argument("--a", required=True, help="label=inventory.json")
    pd.add_argument("--b", required=True, help="label=inventory.json")
    pd.add_argument("--output", required=True)
    args = p.parse_args()
    if args.cmd == "inventory":
        inv = inventory(args.tree, args.sevenzip)
        Path(args.output).write_text(json.dumps(inv, indent=1) + "\n", encoding="utf-8")
        print("%s: %d files, %d bytes" % (args.tree, inv["files"], inv["bytes"]))
    else:
        (la, fa), (lb, fb) = (s.split("=", 1) for s in (args.a, args.b))
        a = json.loads(Path(fa).read_text(encoding="utf-8"))
        b = json.loads(Path(fb).read_text(encoding="utf-8"))
        d = diff(la, a, lb, b)
        Path(args.output).write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
        print(json.dumps({k: d[k] for k in ("files", "bytes", "paths_equal", "same_size_files", "status_counts",
                                            "pe_files", "pe_machines")}, indent=1))
        print("only in %s: %s" % (la, d["only_in_" + la][:10]))
        print("only in %s: %s" % (lb, d["only_in_" + lb][:10]))
        for rel, r in d["differences"].items():
            if r["status"].startswith("pe") or r["status"] == "different":
                extra = ""
                if "pe" in r:
                    secs = {n: (v["virtual_size_delta"], v["bytes_equal"]) for n, v in r["pe"]["sections"].items() if isinstance(v, dict)}
                    extra = " sections(delta,equal)=%s imports_equal=%s exports_equal=%s" % (
                        secs, r["pe"]["imports_equal"], r["pe"]["exports_equal"])
                print("  %-45s %-36s %s%s" % (rel, r["status"], r["size"], extra))


if __name__ == "__main__":
    main()
