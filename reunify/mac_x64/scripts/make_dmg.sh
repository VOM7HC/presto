#!/bin/sh
# Package an Opera.app into a UDZO disk image with the legacy job's commands
# (.github/workflows/macos-x64.yml, "Verify x86_64 and package .dmg"):
# ditto the bundle into a staging folder next to an Applications symlink and
# run hdiutil create -volname Opera -format UDZO.
#
#   scripts/make_dmg.sh APP DMG STAGING_DIR
#
# STAGING_DIR is created and removed again; it must not exist.
set -eu
app=${1:?usage: make_dmg.sh APP DMG STAGING_DIR}
dmg=${2:?usage: make_dmg.sh APP DMG STAGING_DIR}
staging=${3:?usage: make_dmg.sh APP DMG STAGING_DIR}
test -d "$app"
test "$(lipo -archs "$app/Contents/MacOS/Opera")" = "x86_64"
if [ -e "$staging" ]; then echo "make_dmg.sh: $staging already exists" >&2; exit 1; fi
mkdir -p "$staging" "$(dirname "$dmg")"
ditto "$app" "$staging/Opera.app"
ln -s /Applications "$staging/Applications"
hdiutil create -volname "Opera" -srcfolder "$staging" -ov -format UDZO "$dmg"
rm -rf "$staging"
ls -l "$dmg"
