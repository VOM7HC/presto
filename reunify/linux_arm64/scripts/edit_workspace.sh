#!/bin/sh
# Create and build a disposable copy of the checkout for the edit tests.
#
#   scripts/edit_workspace.sh DEST [JOBS]
#
# DEST becomes a detached Git worktree of HEAD plus the current (possibly
# uncommitted) port files, built from clean with the release presets. The
# edit tests (verify.py edits) then modify DEST's own canonical files. DEST
# must not exist yet; remove it afterwards with `git worktree remove --force`.
set -eu
dest=${1:?usage: edit_workspace.sh DEST [JOBS]}
jobs=${2:-$(nproc)}
port=$(cd "$(dirname "$0")/.." && pwd -P)
canonical=$(cd "$port/../.." && pwd -P)
if [ -e "$dest" ]; then echo "edit_workspace.sh: $dest already exists" >&2; exit 1; fi
git -C "$canonical" worktree add --detach "$dest" HEAD
dest=$(cd "$dest" && pwd -P)
# Bring the port (tracked or not) and any uncommitted product edits along.
(cd "$canonical" && git diff --binary HEAD -- . ':(exclude)reunify/linux_arm64') | (cd "$dest" && git apply --allow-empty --binary)
mkdir -p "$dest/reunify/linux_arm64"
(cd "$port" && tar --exclude=./out --exclude=__pycache__ -cf - .) | (cd "$dest/reunify/linux_arm64" && tar -xf -)
"$dest/reunify/linux_arm64/scripts/build.sh" --clean edit-base -- -j "$jobs"
# Hash the edit workspace's clean package separately from the candidate.
(cd "$dest/reunify/linux_arm64/out/release" && sha256sum packages/*.deb > evidence/edit-base/SHA256SUMS)
echo "edit workspace: $dest/reunify/linux_arm64"
