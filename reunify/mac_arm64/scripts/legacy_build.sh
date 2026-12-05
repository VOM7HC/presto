#!/bin/sh
# Build the legacy Xcode Release product in a clean worktree with the legacy
# job's commands (.github/workflows/macos-arm64.yml) and package its DMG.
#
#   scripts/legacy_build.sh WORKTREE EVIDENCE_DIR
#
# WORKTREE must be a clean checkout of the commit the CMake snapshot is taken
# from (for example `git worktree add --detach PATH HEAD`). It is built in
# place and not deleted. EVIDENCE_DIR receives the logs, the evaluated Xcode
# settings, the generated project inventory and Opera-macos-arm64.dmg.
set -eu
worktree=${1:?usage: legacy_build.sh WORKTREE EVIDENCE_DIR}
evidence=${2:?usage: legacy_build.sh WORKTREE EVIDENCE_DIR}
here=$(cd "$(dirname "$0")" && pwd -P)
worktree=$(cd "$worktree" && pwd -P)
mkdir -p "$evidence"
evidence=$(cd "$evidence" && pwd -P)

if [ -n "$(git -C "$worktree" status --porcelain --untracked-files=all)" ]; then
  echo "legacy_build.sh: $worktree is not a clean checkout" >&2
  exit 1
fi
test "$(uname -m)" = "arm64" || { echo "legacy_build.sh: expected a native Apple silicon host" >&2; exit 1; }
test "$(sysctl -n sysctl.proc_translated 2>/dev/null || echo 0)" = "0" || { echo "legacy_build.sh: running translated" >&2; exit 1; }

# The legacy job's environment: XML::Twig from ~/perl5 and a `python` alias.
export PERL5LIB="${PERL5LIB:-$HOME/perl5/lib/perl5}"
shim="$evidence/python-shim"
mkdir -p "$shim"
ln -sf "$(command -v python3)" "$shim/python"
export PATH="$shim:$PATH"

"$here/toolchain.sh" > "$evidence/toolchain.txt"
xcb="xcodebuild -project Opera.xcodeproj -configuration Release ARCHS=arm64 ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO"
{
  echo "worktree: $worktree"
  echo "commit: $(git -C "$worktree" rev-parse HEAD)"
  echo "command: python3 modules/hardcore/scripts/sourcessetup.py --ignore-missing-sources   (exit 0 or 2)"
  echo "command: mkdir -p platforms/mac/Opera.xcodeproj output/Release"
  echo "command: perl platforms/mac/scripts/prebuildscript.pl $worktree/platforms/mac $worktree/output/Release Release 0 arm64"
  echo "command: write platforms/mac/Resources/{Info,version}.plist from the workflow here-documents"
  echo "command: (cd platforms/mac && $xcb -target OperaFramework build)"
  echo "command: (cd platforms/mac && $xcb -target OperaApp build)"
  echo "command: scripts/make_dmg.sh output/Release/Opera.app Opera-macos-arm64.dmg"
  echo "started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$evidence/legacy-command.txt"

cd "$worktree"
rc=0
python3 modules/hardcore/scripts/sourcessetup.py --ignore-missing-sources > "$evidence/legacy-sourcessetup.log" 2>&1 || rc=$?
if [ "$rc" -ne 0 ] && [ "$rc" -ne 2 ]; then
  echo "legacy_build.sh: sourcessetup.py failed ($rc)" >&2; exit "$rc"
fi
mkdir -p platforms/mac/Opera.xcodeproj output/Release
perl platforms/mac/scripts/prebuildscript.pl "$worktree/platforms/mac" "$worktree/output/Release" Release 0 arm64 \
  > "$evidence/legacy-prebuild.log" 2>&1
python3 -I "$here/ci_plists.py" write --workflow "$worktree/.github/workflows/macos-arm64.yml" \
  --product "$here/../product/Resources" --resources "$worktree/platforms/mac/Resources"
plutil -lint platforms/mac/Resources/Info.plist platforms/mac/Resources/version.plist
cp platforms/mac/Opera.xcodeproj/module.sources "$evidence/legacy-module.sources"
cp platforms/mac/Opera.xcodeproj/project.pbxproj "$evidence/legacy-project.pbxproj"

cd platforms/mac
mkdir -p "$evidence/settings"
for target in OperaFramework OperaApp PluginWrapper64 Update; do
  $xcb -target "$target" -showBuildSettings > "$evidence/settings/$target.txt" 2>&1
done
start=$(date +%s)
status=0
{
  $xcb -target OperaFramework build && $xcb -target OperaApp build
} > "$evidence/legacy-build.log" 2>&1 || status=$?
end=$(date +%s)
echo "build_seconds: $((end - start))" >> "$evidence/legacy-command.txt"
echo "finished: $(date -u +%Y-%m-%dT%H:%M:%SZ) status $status" >> "$evidence/legacy-command.txt"
if [ "$status" -ne 0 ]; then
  grep -n "error:" "$evidence/legacy-build.log" | head -20 >&2
  echo "legacy_build.sh: xcodebuild failed ($status); see $evidence/legacy-build.log" >&2
  exit "$status"
fi
cd "$worktree"
rm -f "$evidence/Opera-macos-arm64.dmg"
"$here/make_dmg.sh" output/Release/Opera.app "$evidence/Opera-macos-arm64.dmg" "$evidence/dmg-staging"
shasum -a 256 "$evidence/Opera-macos-arm64.dmg" | tee "$evidence/Opera-macos-arm64.dmg.sha256"
