#!/bin/sh
# Create and build a disposable copy of the checkout for the edit tests.
#
#   scripts/edit_workspace.sh DEST
#
# DEST becomes a detached Git worktree of HEAD plus the current (possibly
# uncommitted) port files and product edits, built from clean with the release
# presets. The edit tests (verify.py edits) then modify DEST's own canonical
# files and workspace. Its DMG stays in DEST/reunify/mac_arm64/out/release/packages
# and never replaces the main workspace's. DEST must not exist yet; remove it
# afterwards with `git worktree remove --force DEST`.
set -eu
dest=${1:?usage: edit_workspace.sh DEST}
port=$(cd "$(dirname "$0")/.." && pwd -P)
canonical=$(cd "$port/../.." && pwd -P)
if [ -e "$dest" ]; then echo "edit_workspace.sh: $dest already exists" >&2; exit 1; fi
mkdir -p "$(dirname "$dest")"
dest="$(cd "$(dirname "$dest")" && pwd -P)/$(basename "$dest")"
git -C "$canonical" worktree add --detach "$dest" HEAD
(cd "$canonical" && git diff --binary HEAD -- . ':(exclude)reunify/mac_arm64') | (cd "$dest" && git apply --allow-empty --binary)
mkdir -p "$dest/reunify/mac_arm64"
(cd "$port" && tar --exclude=./out --exclude=__pycache__ -cf - .) | (cd "$dest/reunify/mac_arm64" && tar -xf -)
"$dest/reunify/mac_arm64/scripts/build.sh" --clean edit-base
echo "edit workspace: $dest/reunify/mac_arm64"
