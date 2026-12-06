"""Exercise an already configured Windows union build in a disposable linked worktree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, required=True, help="disposable linked worktree")
    parser.add_argument("--target", choices=["windows_x64", "windows_arm64"], required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    checkout = args.checkout.absolute()
    union = checkout / "reunify/union"
    release = union / "out" / args.target / "release"
    evidence = args.evidence.absolute()
    evidence.mkdir(parents=True, exist_ok=True)
    commands = []
    results = {}

    def run(label, command, cwd):
        commands.append({"step": label, "argv": list(map(str, command)), "cwd": str(cwd)})
        (evidence / "commands.json").write_text(json.dumps(commands, indent=2))
        with (evidence / (label + ".log")).open("w") as log:
            subprocess.run(command, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, check=True)

    def build(label):
        run(label, ["cmake", "--build", "--preset", args.target, "--target", "OperaMAPI",
                    "--", "/m:1", "/p:CL_MPCount=1"], union)

    def check(label, value):
        results[label] = bool(value)
        (evidence / "checks.json").write_text(json.dumps(results, indent=2))
        if not value:
            raise RuntimeError(label)

    manifest = checkout / "platforms/windows/module.sources"
    probe_rel = "platforms/windows/mapi/union_manifest_probe.cpp"
    probe = checkout / probe_rel
    if not (checkout / ".git").is_file() or not (release / "build/CMakeCache.txt").is_file():
        raise ValueError("pass a configured disposable linked worktree")
    if probe.exists() or subprocess.check_output(["git", "status", "--porcelain", "--", "platforms/windows"],
                                                 cwd=checkout).strip():
        raise ValueError("test requires clean Windows product inputs")
    original = manifest.read_bytes()
    original_mtime = manifest.stat().st_mtime_ns
    inventory = release / "build/presto_setup/inventory.cmake"
    object_dir = release / "build/OperaMAPI.dir/Release"
    generated = release / "source/adjunct/m2/src/generated/g_message_m2_mapimessage.cpp"
    obj = object_dir / (generated.stem + ".obj")
    image = release / "build/bin/Release/OperaMAPI.dll"

    build("baseline")
    initial_inventory = digest(inventory)
    before_image = image.stat().st_mtime_ns
    before_obj = obj.stat().st_mtime_ns
    before_source = digest(generated)
    generated.unlink()
    build("missing-generated")
    check("missing source regenerated with original contents", digest(generated) == before_source)
    check("regenerated source compiled and MAPI relinked", obj.stat().st_mtime_ns > before_obj and
          image.stat().st_mtime_ns > before_image)
    check("missing source retained inventory", digest(inventory) == initial_inventory)

    probe.write_text('#include "core/pch.h"\nint presto_manifest_probe() { return 7; }\n')
    try:
        run("track-probe", ["git", "add", "--intent-to-add", "--", probe_rel], checkout)
        manifest.write_bytes(original + b"\nmapi/union_manifest_probe.cpp # [component=mapi]\n")
        before_image = image.stat().st_mtime_ns
        build("manifest-edit")
        check("manifest changed inventory and compiled new MAPI object",
              digest(inventory) != initial_inventory and probe_rel in inventory.read_text() and
              (object_dir / "union_manifest_probe.obj").is_file())
        check("manifest edit relinked MAPI in the same invocation", image.stat().st_mtime_ns > before_image)
    finally:
        manifest.write_bytes(original)
        run("untrack-probe", ["git", "restore", "--staged", "--", probe_rel], checkout)
        probe.unlink()
    build("manifest-revert")
    check("reverting manifest restored original inventory", digest(inventory) == initial_inventory)
    os.utime(manifest, ns=(manifest.stat().st_atime_ns, original_mtime))
    check("disposable canonical product inputs clean", not subprocess.check_output(
        ["git", "status", "--porcelain", "--", ".", ":(exclude)reunify", ":(exclude).github", ":(exclude)document"],
        cwd=checkout).strip())


if __name__ == "__main__":
    main()
