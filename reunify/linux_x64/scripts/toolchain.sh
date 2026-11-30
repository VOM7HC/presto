#!/bin/sh
# Print the host, toolchain and build dependency versions used by both builds.
set -u
echo "uname: $(uname -srm)"
. /etc/os-release 2>/dev/null && echo "os: $PRETTY_NAME"
echo "nproc: $(nproc)"
for tool in gcc g++ ld python3 perl yasm make ninja cmake dpkg-deb fakeroot pkg-config; do
  if command -v "$tool" >/dev/null 2>&1; then
    case $tool in
      perl) v=$(perl -e 'print $^V') ;;
      *) v=$("$tool" --version 2>&1 | head -n 1) ;;
    esac
    echo "$tool: $v"
  else
    echo "$tool: missing"
  fi
done
echo "XML::Twig: $(perl -MXML::Twig -e 'print $XML::Twig::VERSION' 2>&1)"
for p in build-essential pkgconf python3 yasm zip fakeroot dpkg-dev libxml-twig-perl \
         libfreetype-dev libfontconfig-dev libsm-dev libice-dev libxext-dev libxrender-dev libx11-dev \
         libgtk2.0-dev libgtk-3-dev libsqlite3-dev libtinyxml-dev libcurl4-openssl-dev libcups2-dev \
         cmake ninja-build binutils libc6-dev; do
  dpkg-query -W -f='package: ${Package} ${Version}\n' "$p" 2>/dev/null || echo "package: $p missing"
done
for pc in freetype2 fontconfig sm ice xext xrender x11 gtk+-2.0 gtk+-unix-print-2.0 gtk+-3.0 gtk+-unix-print-3.0 sqlite3 tinyxml libcurl; do
  echo "pkg-config $pc: $(pkg-config --modversion "$pc" 2>&1)"
done
