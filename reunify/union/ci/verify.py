"""Build and inspect union, optionally beside standalone and a fresh legacy reference.

Examples (from the checkout):
  python reunify/union/ci/verify.py windows_x64
  python reunify/union/ci/verify.py mac_arm64 --compare --fresh-legacy
  python reunify/union/ci/verify.py windows_x64 --existing --compare --standalone-workspace PATH
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from artifacts import compare, digest, inspect, preserve, read, write
from build_settings import collect, request_model

UNION = Path(__file__).resolve().parents[1]
ROOT = UNION.parents[1]
TARGETS = [f"{platform}_{arch}" for platform in ("windows", "mac", "linux") for arch in ("x64", "arm64")]


class Commands:
    def __init__(self, out):
        self.out = out
        self.commands = []

    def __call__(self, args, cwd=ROOT, check=True, capture=False):
        args = list(map(str, args))
        if args[0].endswith(".py") or args[0] == "-c":
            args = [sys.executable, "-B"] + args
        label = f"{len(self.commands) + 1:02d}-{Path(args[0]).stem}.log"
        record = {"cwd": str(cwd), "argv": args, "log": label}
        self.commands.append(record)
        write(self.out / "commands.json", self.commands)
        print(f"[{cwd}] {args} -> {label}", flush=True)
        logfile = self.out / label
        with logfile.open("wb") as log:
            result = subprocess.run(args, cwd=cwd, stdout=log, stderr=subprocess.STDOUT)
        record["exit"] = result.returncode
        write(self.out / "commands.json", self.commands)
        if check and result.returncode:
            with logfile.open("rb") as log:
                log.seek(max(0, logfile.stat().st_size - 4096))
                print(log.read().decode(errors="replace"))
            result.check_returncode()
        return logfile.read_text(errors="replace") if capture else result.returncode


def fresh_legacy(target, scripts, out, run):
    # The worktree and its build products stay isolated from both CMake snapshots.
    base = Path(tempfile.mkdtemp(prefix="leg-", dir=os.environ.get("RUNNER_TEMP")))
    checkout = base / "src"
    run(["git", "-c", f"core.hooksPath={base / 'empty-hooks'}", "worktree", "add", "--detach", checkout, "HEAD"])
    evidence = out / "legacy-build"
    if target.startswith("windows"):
        run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", scripts / "legacy_build.ps1",
             "-Worktree", checkout, "-Evidence", evidence, "-VcpkgRoot", os.environ["VCPKG_ROOT"],
             "-SevenZipDir", os.environ["PRESTO_7Z_DIR"]])
        return evidence / "legacy/stage"
    run(["bash", scripts / "legacy_build.sh", checkout, evidence])
    if target.startswith("linux"):
        artifact, = (evidence / "package").glob("*.deb")
    else:
        artifact, = evidence.glob("*.dmg")
    return artifact


def build(target, role, ws, args, out, run):
    union = role == "union"
    port = UNION if union else UNION.parent / target
    preset = target if union else "release"
    cmake = os.environ.get("PRESTO_CMAKE", "cmake")
    builddir = ws / "build"
    if args.existing and not (builddir / "CMakeCache.txt").is_file():
        raise RuntimeError(f"--existing requires a configured build at {builddir}")
    model_build = builddir / "product" if target.startswith("mac_") else builddir
    request_model(model_build)
    configure = [cmake, "--preset", preset]
    override = not union and (args.standalone_workspace or args.same_path)
    if override:
        configure += ["-B", builddir, "-DPRESTO_WORKSPACE_DIR=" + ws.as_posix()]
    if not args.existing or not any((model_build / ".cmake/api/v1/reply").glob("index-*.json")):
        run(configure, cwd=port)
    cmd = ([cmake, "--build", builddir, "--config", "Release", "--target", "stage"] if override else
           [cmake, "--build", "--preset", preset])
    # Existing workspaces also stage incrementally. Configure-time generators
    # can change headers when a file-API query creates its first reply.
    run(cmd if os.environ.get("CMAKE_BUILD_PARALLEL_LEVEL") else cmd + ["--parallel"], cwd=port)
    platform = target.split("_")[0]
    settings = collect(ws, port / platform if union else port, target, run)
    write(out / (role + "-settings.json"), settings)
    if platform == "windows":
        return ws / "stage"
    artifact, = (ws / "packages").glob("*.deb" if platform == "linux" else "*.dmg")
    return artifact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=TARGETS)
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--fresh-legacy", action="store_true")
    parser.add_argument("--existing", action="store_true")
    parser.add_argument("--same-path", action="store_true",
                        help="Build in successive fresh directories at the same absolute path")
    parser.add_argument("--standalone-workspace", type=Path)
    args = parser.parse_args()
    if args.same_path and (not args.compare or args.existing or args.standalone_workspace):
        parser.error("--same-path requires a fresh comparison with default workspaces")
    if (args.fresh_legacy or args.standalone_workspace) and not args.compare:
        parser.error("--fresh-legacy and --standalone-workspace require --compare")
    target = args.target
    union_ws = UNION / "out" / target / "release"
    port = UNION.parent / target
    workspaces = {}
    if args.compare:
        workspaces["standalone"] = (args.standalone_workspace or (port / "out/release")).resolve()
    workspaces["union"] = union_ws
    if len(set(workspaces.values())) != len(workspaces):
        parser.error("standalone and union require separate workspaces")
    evidence = union_ws / "evidence/ci"
    if args.same_path:
        # __FILE__, linker debug records and compiler-generated names can all
        # depend on the absolute path. Keep evidence outside the directory
        # being archived, and never move a pre-existing build.
        evidence = union_ws.parent / "comparisons"
        if os.path.lexists(union_ws):
            raise FileExistsError(f"same-path comparison requires an unused workspace: {union_ws}")
    evidence.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="run-", dir=evidence))
    print(f"Evidence: {out}", flush=True)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            print("evidence=" + out.relative_to(ROOT).as_posix(), file=f)
    run = Commands(out)
    scripts = port / "scripts"
    run(["git", "rev-parse", "HEAD"])
    run([os.environ.get("PRESTO_CMAKE", "cmake"), "--version"])
    if not target.startswith("windows"):
        run(["bash", scripts / "toolchain.sh"])
    products = {}
    inventories = {}
    hashes = {}
    for role, ws in workspaces.items():
        if args.same_path:
            ws = union_ws
            ws.mkdir()
        source = build(target, role, ws, args, out, run)
        products[role] = preserve(source, out / role)
        hashes[role] = digest(products[role])
        write(out / "digests.json", hashes)
        if args.same_path:
            inventories[role] = inspect(target, ws, products[role], scripts, out, run, role)
            if role == "standalone":
                # Retain the complete reference, including its own cache and
                # objects. Union starts with an empty directory at this path.
                archive = Path(tempfile.mkdtemp(prefix="reference-", dir=union_ws.parent))
                ws.rename(archive / "release")
                write(out / "reference.json", {"built_at": str(ws), "archived_at": str(archive / "release")})
    review = {}
    if args.compare:
        left, right = [read(out / (role + "-settings.json")) for role in workspaces]
        review["build_settings"] = {k: left[k] == right[k] for k in left}
        review["settings_differences"] = {k: [name for name in sorted(set(left[k]) | set(right[k]))
                                              if left[k].get(name) != right[k].get(name)]
                                          for k in ("settings", "inventory")}
    if args.fresh_legacy:
        products["legacy"] = fresh_legacy(target, scripts, out, run)
        hashes["legacy"] = digest(products["legacy"])
        write(out / "digests.json", hashes)
    for role, artifact in products.items():
        if role not in inventories:
            inventories[role] = inspect(target, workspaces.get(role), artifact, scripts, out, run, role)
    if args.compare:
        if target.startswith("windows"):
            review["build_settings"]["coff_member_machines"] = (
                read(out / "standalone-coff.json") == read(out / "union-coff.json"))
        review["standalone_vs_union"] = compare(target, scripts, inventories["standalone"], inventories["union"],
                                                out, run, [] if args.same_path else
                                                [ws / "source" for ws in workspaces.values()])
    if args.fresh_legacy:
        review["legacy_vs_standalone"] = compare(target, scripts, inventories["legacy"], inventories["standalone"], out, run)
    write(out / "review.json", review)
    smoke = [scripts / "smoke.py", "--work", out / "smoke-work", "--output", out / "smoke.json"]
    for role, artifact in products.items():
        smoke.extend(["--product", f"{role}={artifact}"])
    run(smoke)
    for role, artifact in products.items():
        if digest(artifact) != hashes[role]:
            raise RuntimeError(f"{role} changed during comparison or smoke")
    upload = products["union"]
    print(f"Verified {upload} SHA-256 {hashes['union']}", flush=True)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            print("artifact=" + upload.relative_to(ROOT).as_posix(), file=f)
    if args.compare and (not all(review["build_settings"].values())
                         or not review["standalone_vs_union"]["structural_pass"]
                         or review["standalone_vs_union"]["unclassified_differences"]):
        print(f"Open standalone-to-union differences require review. See {out / 'review.json'}.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
