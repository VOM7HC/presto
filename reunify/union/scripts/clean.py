"""Remove generated directories inside one native union workspace."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import stat

UNION = Path(__file__).absolute().parents[1]
TARGETS = {f"{platform}_{arch}" for platform in ("windows", "mac", "linux")
           for arch in ("x64", "arm64")}


def check_chain(path):
    for part in [*reversed(path.parents), path]:
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError(f"redirected cleanup path: {part}")


def clean(workspace: Path, relative_paths: list[str]):
    workspace = Path(workspace).absolute()
    if (workspace.parent.parent != UNION / "out" or
            workspace.parent.name not in TARGETS or workspace.name != "release"):
        raise ValueError(f"unexpected union workspace: {workspace}")
    paths = []
    for value in relative_paths:
        relative = Path(value)
        if relative.anchor or not relative.parts or ".." in relative.parts:
            raise ValueError(f"expected a workspace-relative directory: {value}")
        path = workspace / relative
        check_chain(path)
        if path.exists() and not path.is_dir():
            raise ValueError(f"expected a directory: {path}")
        paths.append(path)
    for path in paths:
        if path.exists():
            shutil.rmtree(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("relative_paths", nargs="+")
    args = parser.parse_args()
    clean(args.workspace, args.relative_paths)
