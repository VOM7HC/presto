#!/bin/sh
# Configure, build and stage with the release presets, logging into
# out/release/evidence/<label>/.
#
#   scripts/build.sh [--clean] [LABEL] [-- extra xcodebuild args for the product build]
#
# --clean removes out/release/{source,build,stage,packages} first (never the
# evidence directory). LABEL must be a single directory name (default: build).
# CMAKE selects the cmake binary (default: cmake on PATH). The environment
# matches the legacy job's: PERL5LIB for XML::Twig and a `python` alias.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd -P)
clean=0
if [ "${1:-}" = "--clean" ]; then clean=1; shift; fi
label=${1:-build}
[ $# -gt 0 ] && shift
[ "${1:-}" = "--" ] && shift
case $label in
  ''|.|..|*/*) echo "build.sh: LABEL must be a single directory name" >&2; exit 2 ;;
esac
cmake=${CMAKE:-cmake}
ws="$here/out/release"
evidence="$ws/evidence/$label"
mkdir -p "$ws"
if [ -L "$here/out" ] || [ -L "$ws" ]; then echo "build.sh: refusing a symlinked workspace $ws" >&2; exit 1; fi
if [ "$clean" -eq 1 ]; then
  for d in source build stage packages; do
    target="$ws/$d"
    if [ -L "$target" ]; then echo "build.sh: refusing to remove symlink $target" >&2; exit 1; fi
    case $(cd "$ws" && pwd -P)/$d in
      "$here"/out/release/source|"$here"/out/release/build|"$here"/out/release/stage|"$here"/out/release/packages)
        rm -rf -- "$target" ;;
      *) echo "build.sh: $target is outside the workspace" >&2; exit 1 ;;
    esac
  done
fi
mkdir -p "$evidence"
export PERL5LIB="${PERL5LIB:-$HOME/perl5/lib/perl5}"
shim="$ws/evidence/python-shim"
mkdir -p "$shim"
ln -sf "$(command -v python3)" "$shim/python"
export PATH="$shim:$PATH"
if [ $# -gt 0 ]; then export PRESTO_XCODEBUILD_ARGS="$*"; fi
"$here/scripts/toolchain.sh" > "$evidence/toolchain.txt"
echo "cmake-used: $("$cmake" --version | head -n 1) ($(command -v "$cmake" || echo "$cmake"))" >> "$evidence/toolchain.txt"
{
  echo "commit: $(git -C "$here" rev-parse HEAD)"
  echo "port: $here"
  echo "clean: $clean"
  echo "command: cmake --preset release"
  echo "command: cmake --build --preset release"
  echo "xcodebuild-args: ${PRESTO_XCODEBUILD_ARGS:-}"
  echo "started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$evidence/commands.txt"
# A full build's xcodebuild log holds hundreds of megabytes of clang warnings;
# copy it as an APFS clone (no extra space until either copy changes).
copy_log() { cp -c "$1" "$2" 2>/dev/null || cp "$1" "$2"; }
cd "$here"
start=$(date +%s)
"$cmake" --preset release > "$evidence/configure.log" 2>&1 || { tail -40 "$evidence/configure.log" >&2; exit 1; }
mid=$(date +%s)
"$cmake" --build --preset release > "$evidence/build.log" 2>&1 || { copy_log "$ws/build/presto_setup/logs/product-build.log" "$evidence/product-build.log" 2>/dev/null; grep -n "error:\|failed\|FAILED" "$evidence/build.log" | head -20 >&2; tail -30 "$evidence/build.log" >&2; exit 1; }
end=$(date +%s)
echo "configure_seconds: $((mid - start))" >> "$evidence/commands.txt"
echo "build_seconds: $((end - mid))" >> "$evidence/commands.txt"
echo "finished: $(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$evidence/commands.txt"
copy_log "$ws/build/presto_setup/logs/product-build.log" "$evidence/product-build.log"
ls -l "$ws/packages/Opera-macos-arm64.dmg"
cat "$ws/packages/Opera-macos-arm64.dmg.sha256"
