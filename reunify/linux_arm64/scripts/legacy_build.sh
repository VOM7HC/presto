#!/bin/sh
# Build the legacy Flower Release .deb in a clean worktree with the CI command
# and copy the package, build log and toolchain record into the evidence tree.
#
#   scripts/legacy_build.sh WORKTREE EVIDENCE_DIR [JOBS]
#
# WORKTREE must be a clean checkout of the same commit as the CMake snapshot
# (for example `git worktree add --detach /path/leg HEAD`). It is not deleted.
set -eu

worktree=${1:?usage: legacy_build.sh WORKTREE EVIDENCE_DIR [JOBS]}
evidence=${2:?usage: legacy_build.sh WORKTREE EVIDENCE_DIR [JOBS]}
jobs=${3:-$(nproc)}
here=$(cd "$(dirname "$0")" && pwd)

worktree=$(cd "$worktree" && pwd -P)
mkdir -p "$evidence"
evidence=$(cd "$evidence" && pwd -P)

if [ -n "$(git -C "$worktree" status --porcelain --untracked-files=all)" ]; then
  echo "legacy_build.sh: $worktree is not a clean checkout" >&2
  exit 1
fi

"$here/toolchain.sh" > "$evidence/toolchain.txt"
{
  echo "worktree: $worktree"
  echo "commit: $(git -C "$worktree" rev-parse HEAD)"
  echo "jobs: $jobs"
  echo "command: PYTHON=python3 ./flower -j $jobs --release --without-kde4 --without-gstreamer --package=deb"
  echo "started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$evidence/legacy-command.txt"

status=0
(cd "$worktree" && PYTHON=python3 ./flower -j "$jobs" --release --without-kde4 --without-gstreamer --package=deb) \
  > "$evidence/legacy-flower.log" 2>&1 || status=$?
echo "finished: $(date -u +%Y-%m-%dT%H:%M:%SZ) status $status" >> "$evidence/legacy-command.txt"

cp "$worktree/build.log" "$evidence/legacy-build.log" 2>/dev/null || true
if [ "$status" -ne 0 ]; then
  echo "legacy_build.sh: Flower failed ($status); see $evidence/legacy-flower.log" >&2
  exit "$status"
fi
mkdir -p "$evidence/package" "$evidence/link-lists"
set -- "$worktree"/packages/*.deb
if [ "$#" -ne 1 ] || [ ! -f "$1" ]; then
  echo "legacy_build.sh: expected one .deb in $worktree/packages" >&2
  exit 1
fi
# The package, Paxage's records and repack bundle, and Flower's link lists.
cp "$1" "$worktree/packages/packages.list" "$worktree/packages/timestamp.d" "$evidence/package/"
cp "$worktree"/packages/RB-*.tar.xz "$evidence/package/" 2>/dev/null || true
for list in "$worktree"/build/obj/*/*.list; do
  cp "$list" "$evidence/link-lists/$(basename "$(dirname "$list")").list"
done
echo "legacy package: $evidence/package/$(basename "$1")"
