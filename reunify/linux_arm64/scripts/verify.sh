#!/bin/sh
# Run the Linux ARM64 review-gate checks and write out/release/evidence/checks.txt.
#
#   scripts/verify.sh --legacy LEGACY_WORKTREE [--edit-port PORT] [--legacy-repeat WORKTREE]
#                     [--samelen-legacy WORKTREE] [--jobs N] [--no-smoke]
#
# LEGACY_WORKTREE holds a finished legacy build (scripts/legacy_build.sh).
# The main workspace is rebuilt from clean here. PORT is a disposable built
# port directory (scripts/edit_workspace.sh); its .deb also serves as the
# second clean CMake build for the hash baseline. --legacy-repeat names a second
# clean legacy build (legacy reproducibility); --samelen-legacy a legacy build
# whose checkout path has the length of this workspace's snapshot path, which
# makes the libvpx __FILE__ strings comparable byte for byte.
set -eu
port=$(cd "$(dirname "$0")/.." && pwd -P)
canonical=$(cd "$port/../.." && pwd -P)
ws="$port/out/release"
ev="$ws/evidence"
legacy= edit= repeat= samelen= jobs=$(nproc) smoke=1
while [ $# -gt 0 ]; do
  case $1 in
    --legacy) legacy=$(cd "$2" && pwd -P); shift 2 ;;
    --edit-port) edit=$(cd "$2" && pwd -P); shift 2 ;;
    --legacy-repeat) repeat=$(cd "$2" && pwd -P); shift 2 ;;
    --samelen-legacy) samelen=$(cd "$2" && pwd -P); shift 2 ;;
    --jobs) jobs=$2; shift 2 ;;
    --no-smoke) smoke=0; shift ;;
    *) echo "verify.sh: unknown argument $1" >&2; exit 2 ;;
  esac
done
[ -n "$legacy" ] || { echo "verify.sh: --legacy is required" >&2; exit 2; }
py="python3 -I"
status=0
note() { echo "== $*"; }
record() { # name exit-code
  echo "$1 $2" >> "$ev/checks.txt"
  [ "$2" -eq 0 ] || status=1
}
mkdir -p "$ev"
: > "$ev/checks.txt"

note "canonical tree state before the build"
git_state() { git -C "$canonical" status --porcelain=v1 --ignored --untracked-files=all -- . ':(exclude)reunify/linux_arm64/out' | sort; }
git_state > "$ev/canonical-before.txt"

note "clean build and stage"
rc=0; "$port/scripts/build.sh" --clean clean -- -j "$jobs" || rc=$?
record clean_build "$rc"
[ "$rc" -eq 0 ] || exit 1

git_state > "$ev/canonical-after.txt"
rc=0; cmp -s "$ev/canonical-before.txt" "$ev/canonical-after.txt" || rc=1
record canonical_tree_untouched "$rc"

note "stage matches the package"
rc=0; $py "$port/scripts/verify.py" stage --workspace "$ws" --output "$ev/stage-check.json" || rc=$?
record stage_matches_package "$rc"

note "no-op rebuild"
rc=0; $py "$port/scripts/verify.py" noop --port "$port" --output "$ev/noop/noop.json" || rc=$?
record noop_rebuild "$rc"

note "command lines against the legacy build"
rc=0; $py "$port/scripts/cmdlines.py" --legacy-log "$legacy/build.log" --legacy-root "$legacy" \
  --cmake-build "$ws/build" --snapshot "$ws/source" \
  --setup-commands "$ws/build/presto_setup/generator-commands.json" --output "$ev/compare/cmdlines.json" || rc=$?
record command_lines_match "$rc"

note "preserve and hash the packages under review"
# The exact files compared and smoke-tested: copies in evidence/candidate/
# with SHA-256 sums, re-checked at the end and before any CI upload. Edit-test
# packages live in the disposable workspace and never land here.
cand="$ev/candidate"
rm -rf "$cand"; mkdir -p "$cand/legacy" "$cand/cmake"
set -- "$legacy"/packages/*.deb; [ "$#" -eq 1 ] || { echo "verify.sh: expected one legacy .deb" >&2; exit 1; }
cp -p "$1" "$cand/legacy/"
set -- "$ws"/packages/*.deb; [ "$#" -eq 1 ] || { echo "verify.sh: expected one CMake .deb" >&2; exit 1; }
cp -p "$1" "$cand/cmake/"
legacy_deb=$(ls "$cand"/legacy/*.deb)
cmake_deb=$(ls "$cand"/cmake/*.deb)
(cd "$cand" && sha256sum legacy/*.deb cmake/*.deb > SHA256SUMS)
rc=0; cmp -s "$cmake_deb" "$ws/packages/$(basename "$cmake_deb")" || rc=1
record candidate_copied "$rc"
cat "$cand/SHA256SUMS"

note "Debian package comparison"
mkdir -p "$ev/compare"
$py "$port/scripts/compare_deb.py" inventory --deb "$legacy_deb" --workdir "$ev/compare/extract/legacy" --output "$ev/compare/legacy.json"
$py "$port/scripts/compare_deb.py" inventory --deb "$cmake_deb" --workdir "$ev/compare/extract/cmake" --output "$ev/compare/cmake.json"
rc=0; $py "$port/scripts/compare_deb.py" compare --legacy "$ev/compare/legacy.json" --cmake "$ev/compare/cmake.json" \
  --output "$ev/compare/deb-compare.json" | tee "$ev/compare/deb-compare.txt" || rc=$?
record deb_review_gate "$rc"
# Diagnostics for the hash differences (recorded, not gating).
diag() { # name deb workdir-name first.json root-a root-b
  $py "$port/scripts/compare_deb.py" inventory --deb "$2" --workdir "$ev/compare/extract/$1" --output "$ev/compare/$1.json"
  $py "$port/scripts/compare_deb.py" compare --legacy "$4" --cmake "$ev/compare/$1.json" --build-roots "$5" "$6" \
    --output "$ev/compare/$1-compare.json" > "$ev/compare/$1-compare.txt" || true
}
if [ -n "$repeat" ]; then
  diag legacy-repeat "$(ls "$repeat"/packages/*.deb)" x "$ev/compare/legacy.json" "$legacy" "$repeat"
fi
if [ -n "$samelen" ]; then
  # Reversed roles: the same-length legacy build against this CMake build.
  $py "$port/scripts/compare_deb.py" inventory --deb "$(ls "$samelen"/packages/*.deb)" \
    --workdir "$ev/compare/extract/legacy-samelen" --output "$ev/compare/legacy-samelen.json"
  $py "$port/scripts/compare_deb.py" compare --legacy "$ev/compare/legacy-samelen.json" --cmake "$ev/compare/cmake.json" \
    --build-roots "$samelen" "$ws/source" --output "$ev/compare/samelen-compare.json" > "$ev/compare/samelen-compare.txt" || true
fi
if [ -n "$edit" ]; then
  diag cmake-repeat "$(ls "$edit"/out/release/packages/*.deb)" x "$ev/compare/cmake.json" "$ws/source" "$edit/out/release/source"
fi

if [ "$smoke" -eq 1 ]; then
  note "packaged launch smoke test"
  rc=0; $py "$port/scripts/smoke.py" --work "$ev/smoke/work" --output "$ev/smoke/smoke.json" \
    --product "legacy=$legacy_deb" --product "cmake=$cmake_deb" || rc=$?
  record packaged_smoke "$rc"
fi

if [ -n "$edit" ]; then
  note "edit tests in the disposable workspace $edit"
  rc=0; $py "$port/scripts/verify.py" edits --port "$edit" --output "$ev/edits/edits.json" || rc=$?
  record edit_tests "$rc"
fi

note "package hashes after all checks"
rc=0; (cd "$cand" && sha256sum -c SHA256SUMS) || rc=$?
record candidate_hash_unchanged "$rc"

cat "$ev/checks.txt"
exit "$status"
