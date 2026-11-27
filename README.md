# Opera 12.15 Source Code
---

## Build

Read the notes for your platform, then build.

- **Linux (x86-64 and ARM64):** see [Linux x86-64 and ARM64 build notes](#linux-x86-64-and-arm64-build-notes). The release build command is:

  ```bash
  PYTHON=python3 ./flower --release --without-kde4 --without-gstreamer --package=deb
  ```

  `PYTHON` must name a Python 3 interpreter. Add `-v` to print each command and `-j N` to run N jobs in parallel. The binary is written to `build/bin/opera` and the packages to `packages/`.
- **Windows (x64 and ARM64):** open `platforms/windows/Opera_vc2010.sln` in Visual Studio. See [Windows x64 and ARM64 build notes](#windows-x64-and-arm64-build-notes) and [patches/VSInstructions.md](patches/VSInstructions.md) for the VS2010 and VS2015 steps. That guide still describes some 32-bit steps, which no longer apply.
- **macOS (x86_64 and arm64):** see [macOS x86_64 and arm64 build notes](#macos-x86_64-and-arm64-build-notes).

## Patches

Patches for Opera 12.15 are in [patches/](patches/). Before you apply any of them, read [patches/README.md](patches/README.md): it lists which patches apply cleanly to this tree, which are already included, and which no longer apply. You can also get the collection from [openopera-patches](https://github.com/PrestoXen/openopera-patches).

If you found a bug in the original Presto code, report it at [openopera-issues](https://github.com/PrestoXen/openopera-issues).


---

## macOS x86_64 and arm64 build notes

`OperaFramework` and `OperaApp` build for x86_64 and arm64, separately and as a
universal app. The x86_64 deployment target is macOS 10.13; the arm64 target is
macOS 11.0. Both slices of the universal app were launched successfully. The
bundled GStreamer libraries and plugins and the libvpx archive also have arm64
and x86_64 code. This is a build and runtime smoke check, not a release QA:
full browsing and feature-level testing have not been done, and several Mac
features are disabled or stubbed (see below).

### Build

Requirements
- Xcode 16 (macOS SDK 15.1), Perl 5 with `XML::Twig` (installed into
  `~/perl5`), Python 3, yasm.
- `python` must be on PATH for the Xcode prebuild script (only `python3`
  exists on this machine). Use a shim:
  `ln -s "$(which python3)" <dir>/python` and prepend `<dir>` to PATH.

Commands (run from `platforms/mac`; use a `python` shim as described above)

```bash
PERL5LIB=$HOME/perl5/lib/perl5 PATH=<shim-dir>:$PATH \
  xcodebuild -project Opera.xcodeproj -target OperaFramework -configuration Release \
  ARCHS='x86_64 arm64' ONLY_ACTIVE_ARCH=NO CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO build

PERL5LIB=$HOME/perl5/lib/perl5 PATH=<shim-dir>:$PATH \
  xcodebuild -project Opera.xcodeproj -target OperaApp -configuration Release \
  ARCHS='x86_64 arm64' ONLY_ACTIVE_ARCH=NO CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO build
```

For a single-architecture build, replace `ARCHS='x86_64 arm64'` with
`ARCHS=arm64` or `ARCHS=x86_64` and set `ONLY_ACTIVE_ARCH=YES`.

Output: `output/Release/Opera.app`.

Run: `open -n output/Release/Opera.app` (optionally with a URL argument). To
select a slice for a terminal smoke check, use `arch -arm64` or `arch -x86_64`.

### Changes made for macOS architecture support

Build system
- `xcodeconfigs/mainproject.xcconfig`: x86_64 and arm64, clang, macOS 10.13
  minimum for x86_64 and 11.0 for arm64.
- `xcodeconfigs/OperaFramework.xcconfig`: removed the `libSystem.B.dylib`
  weak-library flag (no longer exists on disk); added AVFoundation, CoreMedia,
  CoreVideo.
- `scripts/project-skeleton.txt` and `Opera.xcodeproj/project.pbxproj`:
  QuickTime framework removed (only used under `NO_CARBON`-guarded code).
- `scripts/buildresources.pl`: strips spaces from the version (`12 . 15` → `12.15`).
- `Resources/Info.plist` and `Resources/version.plist`: minimal copies written
  for the local build (both gitignored). The bundle identifier
  `local.build.opera-presto` is a placeholder.
- Python 2 → 3 ports across the hardcore, protobuf, svg, style, and i18n
  table scripts (`data/i18ndata/tables`).
- Compile fixes across many adjunct, modules, and platform files: `#if`
  guards for unimplemented features, and disambiguated overloads
  (`(BOOL)TRUE` / `(BOOL)FALSE` casts).
- libvpx: builds per requested architecture and merges the x86_64 and arm64
  archives for a universal build; asm offsets are rewritten for clang.
- GStreamer: all 32 bundled dylibs and plugins contain only x86_64 and arm64
  slices. The i386 slices were removed; the x86_64 and arm64 slices are
  byte-identical to the previous build.
- Growl: retained for Intel builds; arm64 uses the Cocoa notifications path.
- The legacy standalone auto-update checker uses external x86_64 OpenSSL
  libraries. That checker is not included in `Opera.app` and is not a browser
  runtime dependency.

Platform (Mac)
- Camera: QTKit replaced with AVFoundation (`platforms/mac/pi/device_api/CocoaOpCamera.*`).
- `platforms/mac/embrowser/EmBrowser_mac.cpp`: skin init moved into
  `StartupQuickSecondPhase` (it needs the core folder manager).
- `platforms/mac/pi/MacOpSystemInfo.cpp`: `ERR_NOT_SUPPORTED` stubs for
  device APIs with no Mac implementation yet.
- `platforms/mac/features.h`: disables unimplemented pi APIs (telephony,
  subscriber info, accelerometer, address book, calendar, device state,
  messaging, storage monitor, sensor, power status) and pooling malloc.

Core (shared code made to build on this target)
- `modules/bookmarks`: core `SpeedDialManager` renamed `CoreSpeedDialManager`
  (it collided with the adjunct `SpeedDialManager`).
- `modules/pi/pi_module.cpp`: optional device-API creates treated as non-fatal
  when unsupported.
- `modules/device_api`: filesystem storage monitor and orientation manager are
  optional when unsupported.
- `adjunct/quick/windows/DocumentDesktopWindow.cpp`: `GetActiveDocumentView`
  de-inlined to match its header.

### Known workarounds (must be reviewed)

1. **History autocomplete is disabled** — `modules/search_engine/VisitedSearch.cpp`,
   top of `FastPrefixSearch` (marked `TEMPORARY`). The history-search path
   crashes with a bad free inside `ChainIterator` / `ACTPrefixIterator`.
   Remove the early return once the root cause is fixed.
2. **Shutdown charset cleanup** — `modules/encodings/utility/charsetnames.{h,cpp}`:
   `DetachCharsetName()` stops `~CharsetManager` from freeing a corrupted name.
   This is a symptom fix; it leaks a few strings at exit.
3. **Probe report skipped at shutdown** — `modules/probetools/probetools_module.cpp`
   (`g_folder_manager` check).

### Open issues

- **Root cause of the history-search crash is not found.** Symptoms: a
  pointer to static framework data with an extra `2^35` is freed inside
  `ChainIterator`'s cleanup. Each iterator is created and freed once in the
  code reviewed. Suspects not yet ruled out: pointer truncation or stale
  state in the ACT/BSCache layer, and 32-bit fields such as `BSCache::Item::DiskId`
  (`INT32`) on large index files.
- Features disabled or stubbed (not functional on Mac yet): telephony,
  subscriber info, accelerometer, address book, calendar, device state,
  messaging, storage monitor, sensor, power status, pooling malloc, internal
  spellcheck, Esperanto locale (`eo.po` lacks a `<LanguageName>` header).
- Debug logging to remove before release:
  - `modules/search_engine/ACT.cpp` — `DBGCHAIN` lines in `ACTPrefixIterator` dtor and `Init`.
  - `modules/search_engine/VSIterator.cpp` — `DBGCHAIN` lines in `FastPrefixIterator` dtor and `SetPrefix`.
  - `modules/search_engine/VSIterator.h` — `DBGCHAIN` destructor in `ChainIterator`.
  - Search for `DBGCHAIN` to find them all.

### Not done

- Nothing has been committed. Repo-root build logs (`xcodebuild.log`,
  `sourcessetup.log`, `buildproject.log`, `py2_files.txt`, `build_setup.log`)
  still need deleting before any commit.
- No full automated or feature-level test suite was run. The Release builds
  passed for arm64, x86_64, and universal; the universal app launched under
  both architectures, and the GStreamer libraries loaded and registered their
  plugins under both architectures.

## Windows x64 and ARM64 build notes

The Opera Windows product build and shipping packages target x64 and ARM64;
they do not produce 32-bit x86 or ARM32 product binaries.

Build system
- `platforms/windows/Opera_vc2010.sln`, `autoupdate_checker_vc2010.sln`,
  `libvpx.sln` and `tinyxml.sln` provide x64 and ARM64 configurations.
- `platforms/windows/vcxproj_update.py` generates architecture-matched plugin
  wrappers and OperaMAPI libraries; no 32-bit variants are generated.
- Set `OPERA_WINDOWS_ARCH=x64` or `OPERA_WINDOWS_ARCH=arm64` when packaging.
  x64 is the default. ARM64 binaries are collected from `VS_Output_ARM64`.
- The Windows autoupdate checker reports `x64` or `arm64`.

Architecture-specific code
- libvpx keeps its existing x64 SIMD paths and adds ARM64 NEON variance and
  SAD kernels. Other ARM64 codec operations use the scalar implementation.
- The legacy ECMAScript stack-switch vectors cover x86-64 only (32-bit x86 and ARM vectors were removed). ARM64
  uses the existing Win32-thread context-switch backend until native ARM64
  vectors are available.
- ARM64 crashlog writing and MemGuard hooks are currently disabled.

Removed Windows 32-bit artifacts include the old GStreamer and DirectX x86
payloads, the tiny x86 CRT objects, 32-bit NPAPI and MAPI variants, the x86
crash-log converter, and the x86 installer fixture. libvpx's x86 assembly and
intrinsics remain because x64 builds use them.

The Windows project files were checked for valid XML and matching solution
configurations. The ARM64 Release solution build was compiled on native
Windows ARM64; feature-level runtime tests were not run.

## Linux x86-64 and ARM64 build notes

Linux desktop builds support x86-64 (`x86_64`) and ARM64 (`aarch64`). Build on
the target architecture with GCC; the ARM64 build uses the native AArch64 ABI.
Debian packages use the architecture name `arm64`, while RPM and tar packages
use `aarch64`.

Requirements (Debian/Ubuntu package names):

- `build-essential`, `pkg-config`, `python3`, `yasm`, `zip`, `fakeroot`, `dpkg-dev`
- Perl with `XML::Twig` (`libxml-twig-perl`)
- Development packages: `libfreetype-dev`, `libfontconfig-dev`, `libsm-dev`,
  `libice-dev`, `libxext-dev`, `libxrender-dev`, `libx11-dev`, `libgtk2.0-dev`,
  `libgtk-3-dev`, `libsqlite3-dev`, `libtinyxml-dev`, `libcurl4-openssl-dev`,
  `libcups2-dev`

Build (from the repository root):

```bash
PYTHON=python3 ./flower -j 8 --release --without-kde4 --without-gstreamer --package=deb
```

Output: `build/bin/` holds the binaries. The Debian package is named
`packages/opera-next_12.15.9999_amd64.deb` on x86-64 and
`packages/opera-next_12.15.9999_arm64.deb` on ARM64.

Notes:

- KDE4 and GStreamer are skipped. KDE4 is not installed on a typical system. The
  GStreamer plugin sources need GStreamer 0.10 headers, which current distributions
  do not ship.
- For a low-memory ARM64 binary build, use one compile job and omit debug symbols:
  ```bash
  PYTHON=python3 ./flower -j 1 --release --no-debug-symbols --without-kde4 --without-gstreamer --without-plugins --without-gtk2 --without-gtk3 --without-autoupdatechecker link opera
  ```
  This builds `build/bin/opera` without packaging; GTK, plugin, and standalone
  autoupdate integrations are omitted. Release optimization remains enabled.
- On ARM64, the bundled libvpx builds its portable generic C implementation.
  Carakan's native x86-64 JIT is unavailable, so JavaScript uses its interpreter;
  pseudo-thread execution uses the pthread backend. Linux crash reporting remains
  x86-64-only.
- Linux C++ is built as `gnu++98` with `-fpermissive` (`platforms/flower/module.build/00-gcc.conf.py`),
  the standard this code base was written for.
- Applied in this tree: `patches/LinuxBuildFix.patch`, `patches/FixFreeType.patch`, and the
  `LinuxReleaseFix.patch` flags in `00-gcc.conf.py`. `JSExecutionFix.patch` makes the same
  change, so it is not applied separately. `FalseNullFix.patch`, `Delete_[]_non-array_type.patch`
  and the optional patches (VP9, ClickToActivate, LoadImagesParser) are not applied.
- `flower` runs on Python 3 with the fixes in `platforms/flower/output.py` and `platforms/flower/util.py`.
- The GTK libraries (`liboperagtk2.so`, `liboperagtk3.so`) load at runtime and are not
  listed in the package's `Depends`.

## Linux: 64-bit targets

Linux supports x86-64 and ARM64. No 32-bit target, flag, package, plugin or
library path is built or shipped.

- Build: `platforms/flower/module.build/00-platform.conf.py` asserts an 8-byte word size
  and detects `x86_64` or `aarch64`. The Linux GCC driver adds `-m64` only on x86-64
  (`platforms/quix/module.build/gcc.conf.py`). libvpx uses `x86_64-linux-gcc` on x86-64
  and its portable `generic-gnu` target on AArch64.
- Plugins: the 32-bit (ia32) wrapper is removed. There is no `--with-dual-plugin-wrapper`
  option, no `operapluginwrapper-ia32-linux` binary and no `plugins-dual` package target.
  `pluginwrapperswitcher.sh` always starts the native wrapper. The X11 plugin loader skips
  32-bit ELF plugins (`ELFCLASS32`). The `lib32` plugin search paths are removed from
  `pluginpath-*.ini`.
- Crash logging: `crashlog_linux32.cpp` is removed. Linux crash reporting is available on
  x86-64; ARM64 does not yet have a Linux crash reporter. The 32-bit minidump converter
  `platforms/unix/tools/log2dmp.cpp` is removed.
- Packaging: x86-64 uses `amd64` for Debian and `x86_64` for RPM/tar. ARM64 uses `arm64`
  for Debian and `aarch64` for RPM/tar. The `i386` manifest targets and
  `pluginpath-*-i386.ini` files are gone. The 32-bit `libc6` workaround in
  `platforms/paxage/src/Handlers/Debian.pm` is removed. Debian packages use xz compression,
  since `dpkg-deb -Zlzma` is obsolete. The GStreamer 0.10 dependency is dropped because this
  build does not include GStreamer.
- Tools and tests: the ns4plugins test plugin is built for 64 bits only. The standalone
  ECMAScript build accepts `ARCHITECTURE=AMD64` only.
- Code: the zip loader keeps only its 64-bit size validation. `happy-malloc` uses a 64-bit
  library address range.
- 32-bit ARM code is removed: the ECMAScript and regexp ARM backends, the libvega ARM
  assembly, the ARM and Thumb stack-switch vectors, and the `ARCHITECTURE_ARM` feature.
  `ARCHITECTURE_IA32` stays because the x86-64 JIT is built on it. Its 32-bit branches
  are removed.
- QNX and HP-UX leftovers are removed: `TWEAK_POSIX_GHBN_2R6` (QNX) and
  `TWEAK_POSIX_GHBN_R3` (HP-UX) with their resolver branches, the memtools QNX allocator
  blocks, and the Photon block in `modules/widgets/OpWidget.cpp`.
- Solaris: the Solaris code in Opera-owned sources is removed. That covers the `#ifdef sun`
  blocks in `platforms/posix`, the SunOS `gethostbyname_r` variant and its `TWEAK_POSIX_GHBN_R5`
  tweak, the `struct lifreq` interface ioctl path (`TWEAK_POSIX_USE_LIFREQ_IOCTL`), the Solaris
  `/proc/<pid>/path/a.out` fallback, and the SysV printer-config parsing (`/etc/lp`,
  `/etc/printers.conf`).
- Autoupdate and About text: Opera-owned strings have no `i386` entries, and `x86-64` remains. The vendored OpenSSL copy under `adjunct/autoupdate` keeps its upstream i386 build files.

Left as is:

- The x86 family names for CPU features and the carakan IA32 backend (`ARCHITECTURE_IA32`,
  `SYSTEM_ARCHITECTURE_IA32`, `CPU_FEATURES_IA32_*`). They cover x86-64 too.
- The code that rejects 32-bit plugins (`unix_oppluginlibrary.cpp`, `WindowsOpPluginLibrary.cpp`).
  The loader still has to recognize them in order to skip them.
- Vendored third-party code (libvpx, the OpenSSL copies, GLib headers, hunspell, sqlite,
  dtoa, dlmalloc, the valgrind header). Their upstream 32-bit branches are inactive on x86-64.
- The `i686` entries in `modules/url/module.tweaks` are User-Agent parsing examples.
- Windows and macOS 32-bit branches (`SIXTY_FOUR_BIT`, `_M_IX86`, `TARGET_CPU_X86`, for example in `platforms/crashlog/src/crashlog_mac32.cpp`). They are not compiled on Linux, so they are unverified here.
- Other retired platforms are not part of this pass. EPOC (Symbian), `_WIN32_WCE` and BREW conditions remain in shared code.
- Vendored third-party code keeps most of its upstream OS branches (libvpx, the OpenSSL copies). Three vendored files were edited: `lea_malloc/malloc.c` and `modules/libopeay/crypto/dso/dso_dlfcn.c` drop their NetBSD conditions, and `modules/ns4plugins/test_plugin/nptypes.h` drops the `__sun` condition. Sun's JNI
  headers, the `ELFOSABI_SOLARIS` entry in the ELF OS-ABI table, the Sun copyright notices in the
  IAccessible2 IDL files, and tweak descriptions that name Solaris as a historical example remain.
  No Solaris build target exists.

## macOS: 64-bit plugins only

The 32-bit (QuickDraw/Carbon) plugin path is removed.

- `COMPONENT_PLUGIN_MAC_32` and its `module.components` entry are removed.
- `MacOpPluginLibrary` skips plugins that have no x86_64 slice, and
  `MacPosixBinarySelector` launches only `PluginWrapper64`.
- `MacOpPluginAdapter` uses the Cocoa and CoreGraphics models for every plugin.
