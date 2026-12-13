"""Preserve the native deliverable and verify it with the Stage 1 inspection tools."""
import hashlib
import importlib.util
import json
import os
import shutil
import struct
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha(path):
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
        return digest.hexdigest()


def digest(path):
    if path.is_file():
        return sha(path)
    tree = [(p.relative_to(path).as_posix(), sha(p)) for p in sorted(path.rglob("*")) if p.is_file()]
    if not tree:
        raise ValueError(f"empty staged tree {path}")
    return hashlib.sha256(json.dumps(tree, separators=(",", ":")).encode()).hexdigest()


def preserve(source, dest):
    dest.mkdir()
    copy = dest / source.name
    if source.is_dir():
        shutil.copytree(source, copy)
    else:
        shutil.copy2(source, copy)
    if digest(source) != digest(copy):
        raise RuntimeError(f"copy differs from {source}")
    return copy


def coff(build, expected):
    """Read every COFF archive member's machine, including short import objects and bigobj."""
    report = {}
    for lib in sorted(build.rglob("*.lib")):
        counts = {}
        with lib.open("rb") as f:
            if f.read(8) != b"!<arch>\n":
                raise ValueError(f"invalid COFF archive: {lib}")
            while header := f.read(60):
                if len(header) != 60 or header[-2:] != b"`\n":
                    raise ValueError(f"invalid archive member: {lib}")
                name = header[:16].rstrip()
                size = int(header[48:58])
                start = f.tell()
                if name not in {b"/", b"//", b"/SYM64/", b"/<ECSYMBOLS>/"}:
                    data = f.read(8)
                    machine = data[6:8] if data[:4] == b"\0\0\xff\xff" else data[:2]
                    value = f"0x{int.from_bytes(machine, 'little'):04X}"
                    counts[value] = counts.get(value, 0) + 1
                f.seek(start + size + size % 2)
        report[lib.relative_to(build).as_posix()] = counts
    if not report or any(set(v) != {expected} for v in report.values()):
        raise RuntimeError(f"missing/wrong COFF archive machine {expected}: {report}")
    return report


def inspect(target, ws, artifact, scripts, out, run, role):
    inventory = out / (role + "-inventory.json")
    if target.startswith("windows"):
        expected = "0xAA64" if target.endswith("arm64") else "0x8664"
        seven = Path(os.environ.get("PRESTO_7Z_DIR", r"C:\Program Files\7-Zip")) / "7z.exe"
        run([scripts / "compare.py", "inventory", "--tree", artifact, "--sevenzip", seven, "--output", inventory])
        files = read(inventory)["inventory"]
        required = ["opera.exe", "Opera.dll", "mapi/OperaMAPI.dll", "pluginwrapper/opera_plugin_wrapper.exe",
                    "updatechecker/opera_autoupdate.exe", "locale/en/en.zip", "skin/standard_skin.zip", "encoding.bin"]
        for name in required:
            if name not in files:
                raise RuntimeError(f"{artifact} missing {name}")
        for name, entry in files.items():
            if entry.get("pe_error") or ((name.lower().endswith((".exe", ".dll")) or entry["kind"] == "pe")
                                         and entry.get("pe", {}).get("machine_code") != expected):
                raise RuntimeError(f"wrong or invalid PE: {name}")
            if entry["kind"] == "zip" and not (entry["zip_python_test"] and entry["7z_test_ok"]):
                raise RuntimeError(f"invalid ZIP: {name}")
        if ws:
            write(out / (role + "-coff.json"), coff(ws / "build", expected))
        return inventory
    linux = target.startswith("linux")
    suffix = "deb" if linux else "dmg"
    run([scripts / ("compare_" + suffix + ".py"), "inventory", "--" + suffix, artifact,
         "--workdir", out / "inspection" / role, "--output", inventory])
    data = read(inventory)
    arm = target.endswith("arm64")
    if linux:
        arch, machine = ("arm64", 183) if arm else ("amd64", 62)
        elfs = [e["elf"]["e_machine"] for e in data["entries"].values() if "elf" in e]
        if data["control"]["Architecture"] != arch or len(elfs) != 5 or set(elfs) != {machine}:
            raise RuntimeError(f"invalid Debian architecture or ELF payload: {artifact}")
        if ws:
            run([scripts / "verify.py", "stage", "--workspace", ws, "--output", out / (role + "-stage.json")])
    else:
        arch = "arm64" if arm else "x86_64"
        images = [e["macho"]["archs"] for e in data["entries"].values() if "macho" in e]
        if (len(images) != (36 if arm else 37) or any(a != [arch] for a in images)
                or data["entries"].get("Applications", {}).get("target") != "/Applications"):
            raise RuntimeError(f"invalid DMG payload: {artifact}")
        if ws:
            # The native helper checks assembled, staged and read-only mounted bundles.
            stage_report = out / (role + "-stage")
            stage_report.mkdir()
            run(["-c", "import sys; sys.path.insert(0,sys.argv[1]); import verify; "
                 "sys.exit(0 if verify.check_stage(sys.argv[2],sys.argv[3])['pass'] else 1)",
                 scripts, ws, stage_report])
    return inventory


def pe_content(path, parser):
    """Hash the entire PE except link timestamps and the CodeView build GUID."""
    data = bytearray(path.read_bytes())
    image = parser(data)
    header = struct.unpack_from("<I", data, 0x3c)[0]
    data[header + 8:header + 12] = bytes(4)
    rva, size = image.dirs[6]
    if rva:
        start = image.rva_to_off(rva)
        for offset in range(start, start + size, 28):
            kind, length, _, pointer = struct.unpack_from("<IIII", data, offset + 12)
            data[offset + 4:offset + 8] = bytes(4)
            if kind == 2 and length >= 24 and data[pointer:pointer + 4] == b"RSDS":
                data[pointer + 4:pointer + 20] = bytes(16)
    return hashlib.sha256(data).hexdigest()


def compare(target, scripts, left, right, out, run, roots=()):
    """The old CLIs name their two positional roles legacy/cmake; record the actual roles in the filename."""
    report = out / (left.stem.replace("-inventory", "") + "-vs-" + right.stem.replace("-inventory", "") + ".json")
    if target.startswith("windows"):
        run([scripts / "compare.py", "diff", "--a", left.stem.replace("-inventory", "") + "=" + str(left),
             "--b", right.stem.replace("-inventory", "") + "=" + str(right), "--output", report])
        data = read(report)
        spec = importlib.util.spec_from_file_location("pe_compare", scripts / "compare.py")
        parser = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(parser)
        trees = [Path(read(inventory)["tree"]) for inventory in (left, right)]
        metadata_only = {}
        open_paths = []
        for path, difference in data["differences"].items():
            if difference["status"] in ("lng-timestamp", "zip-same-entries"):
                continue
            if difference["status"] == "pe-same-size-interfaces":
                a, b = [pe_content(tree / path, parser.PE) for tree in trees]
                if a == b:
                    metadata_only[path] = a
                    continue
            open_paths.append(path)
        return {"structural_pass": data["paths_equal"] and not any(
            d["status"] == "pe-interface-different" for d in data["differences"].values()),
                "pe_timestamp_or_guid_only": metadata_only, "unclassified_differences": open_paths}
    linux = target.startswith("linux")
    cmd = [scripts / ("compare_deb.py" if linux else "compare_dmg.py"), "compare",
           "--legacy", left, "--cmake", right, "--output", report]
    if linux and roots:
        cmd.extend(["--build-roots", *roots])
    passed = run(cmd, check=False) == 0
    data = read(report)
    if linux:
        pending = data["files"]["unexplained_hash_differences"]
    else:
        pending = [f["path"] for f in data["files"] if not f["identical"] and
                   not f.get("class", "").startswith("build timestamp only")]
    return {"structural_pass": passed, "unclassified_differences": pending}
