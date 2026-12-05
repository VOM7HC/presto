#!/bin/sh
# Print the host, Xcode, SDK and build dependency versions used by a build.
set -u
echo "uname: $(uname -srm)"
echo "machine: $(sysctl -n machdep.cpu.brand_string 2>/dev/null)"
echo "translated: $(sysctl -n sysctl.proc_translated 2>/dev/null || echo 0)"
echo "ncpu: $(sysctl -n hw.ncpu)"
sw_vers | sed 's/^/sw_vers /'
echo "xcode-select: $(xcode-select -p)"
xcodebuild -version | sed 's/^/xcodebuild: /'
echo "sdk-version: $(xcrun --sdk macosx --show-sdk-version)"
echo "sdk-build: $(xcrun --sdk macosx --show-sdk-build-version 2>/dev/null)"
echo "sdk-path: $(xcrun --sdk macosx --show-sdk-path)"
echo "clang: $(xcrun clang --version | head -n 1)"
echo "clang-path: $(xcrun -f clang)"
echo "ld: $(xcrun ld -v 2>&1 | head -n 1)"
echo "usr-bin-gcc: $(/usr/bin/gcc --version 2>&1 | head -n 1)"
for tool in cmake python3 perl yasm make hdiutil; do
  if command -v "$tool" >/dev/null 2>&1; then
    case $tool in
      perl) v=$(perl -e 'print $^V') ;;
      hdiutil) v=$(command -v hdiutil) ;;
      *) v=$("$tool" --version 2>&1 | head -n 1) ;;
    esac
    echo "$tool: $v ($(command -v "$tool"))"
  else
    echo "$tool: missing"
  fi
done
echo "XML::Twig: $(PERL5LIB="${PERL5LIB:-$HOME/perl5/lib/perl5}" perl -MXML::Twig -e 'print $XML::Twig::VERSION' 2>&1)"
