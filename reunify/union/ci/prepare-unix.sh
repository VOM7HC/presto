#!/usr/bin/env bash
set -euo pipefail
target=$1
if [[ $target == linux_* ]]; then
  sudo apt-get update
  sudo apt-get install -y build-essential pkg-config python3 yasm zip fakeroot dpkg-dev \
    libxml-twig-perl libfreetype-dev libfontconfig-dev libsm-dev libice-dev \
    libxext-dev libxrender-dev libx11-dev libgtk2.0-dev libgtk-3-dev libsqlite3-dev \
    libtinyxml-dev libcurl4-openssl-dev libcups2-dev cmake ninja-build xvfb x11-utils bubblewrap
  if [[ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]]; then
    sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
  fi
else
  if [[ -d /Applications/Xcode_16.1.app ]]; then sudo xcode-select -s /Applications/Xcode_16.1.app; fi
  HOMEBREW_NO_AUTO_UPDATE=1 brew install yasm cpanminus
  cpanm --notest --local-lib="$HOME/perl5" XML::Twig
  export PERL5LIB="$HOME/perl5/lib/perl5"
  echo "PERL5LIB=$PERL5LIB" >> "$GITHUB_ENV"
  mkdir -p "$RUNNER_TEMP/presto-python"
  ln -s "$(command -v python3)" "$RUNNER_TEMP/presto-python/python"
  echo "$RUNNER_TEMP/presto-python" >> "$GITHUB_PATH"
fi
bash "reunify/$target/scripts/toolchain.sh"
