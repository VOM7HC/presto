# Opera 12.15 Source Code
---

## Build

Apply patches for your OS and use 

* `./flower -v -j 1` - on *nix systems 
* visual studio and sln file in `platforms` on Microsoft Windows OSes

## Patches

You can get all patches here: 
https://github.com/PrestoXen/openopera-patches

If you found a bug in original presto code, submit issue here:
https://github.com/PrestoXen/openopera-issues

## Mirrors

Torrent in i2p (setup i2p-router and use i2psnark)
```
magnet:?xt=urn:btih:664901345132aa13322bf4eb5a03192dc4a16b40&tr=http://5m3pd32zx43xk3uz6hvrdksj6tlg7abnjsc3j5kkd2yzctet4nmq.b32.i2p/announce
```
Please, support this torrent by seeding it, even if you already obtained source in different place

https://notabug.org/141243/presto - mirror of old version of this repo - found on ycombinator 

## Discussions

* https://geektimes.ru/post/284588/ (ru) (many useful tips)
* https://boards.4channel.org/g/thread/74446228 (new thread)
* https://www.reddit.com/r/operabrowser/comments/5nk69m/presto_engine_source_code_available_on_github/ (en) (many build tips translated from geektimes)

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

## Windows x64 build notes

The Windows build targets x64 only. All Win32 (x86) platform configurations,
projects and 32-bit binaries were removed.

Build system
- `platforms/windows/Opera_vc2010.sln`, `autoupdate_checker_vc2010.sln`,
  `jsshell_vc2010.sln`, `libvpx.sln` and `tinyxml.sln` list only `x64` platforms.
- `platforms/windows/vcxproj_update.py` no longer generates `plugin_wrapper_32`
  or `OperaMAPI_32`. The `exclude_from` attributes that split the two variants
  were removed from the templates.
- The autoupdate checker reports `x64` (Windows) and `arm64`/`x86_64` (macOS)
  instead of `i386`.

Removed 32-bit artifacts
- `adjunct/desktop_gstreamer/win32/` (GStreamer DLLs), `adjunct/resources/extra/x86/`
  (`D3DCompiler_43.dll`).
- `platforms/windows/noencodepointer.asm`, `noencodepointer.obj`, `nortc.obj`,
  `nowatson.obj`, and the libvpx `noencodepointer.asm` YASM item.
- `desktop_starter`: `LIBCTINY.LIB` and `memfunc.obj` (32-bit tiny CRT). The
  release configurations now link the normal CRT, as the Debug configuration
  already did.
- `Msi.Lib`, `directx-10/x86/d3dcompiler.lib`, `multimedia-player/strmiids.lib`,
  and `selftest/data/testdll.dll`.
- `build_win_vc10.cmd` (the VC-WIN32 OpenSSL build; `build_win_vc10_x64.cmd` stays).
- `adjunct/autoupdate/autoupdate_checker/platforms/mac/libs/i386/`.
- The tinyxml `xmltest.o` build object (32-bit).
- Installer and packaging: the `OperaMAPI_32.dll` copy and registry entry, the
  `opera_plugin_wrapper_32.exe` firewall rule, and the `i386` targets in
  `platforms/windows/packaging/binaries_package_2010.xml` and
  `adjunct/resources/package.xml`.

Consequences
- 32-bit NPAPI plugins are skipped during plugin discovery, because the 32-bit
  plugin wrapper is gone (`WindowsOpPluginLibrary::AddPluginToList`).
- 32-bit mail clients no longer get the OperaMAPI library.

Still 32-bit
- `platforms/windows/selftest/data/opera_install_file_lock.exe` is a 32-bit
  fixture for the installer selftest. The `opera_install_file_lock_sln`
  projects now target x64; rebuild the exe as x64 and replace it.
- `ubs/platforms/win-package/packaging/tools/7zSfx/7zsd.sfx` and `7zsd_original.sfx`
  are 32-bit 7-Zip self-extractor stubs used by the Windows packager. They need
  an x64 stub from the 7-Zip project before the packager can ship x64-only.

Status
- The Windows project files were checked for well-formed XML, and the
  solution-to-project configuration mapping was verified. The projects were
  regenerated from the templates in a scratch copy. A full Visual Studio build
  has not been run.

## Linux and FreeBSD: 64-bit only

- Crash logging: `crashlog_linux32.cpp` and `crashlog_freebsd32.cpp` removed;
  `crashlog_linux64.cpp` and `crashlog_freebsd64.cpp` remain.
- Plugins: the X11 plugin loader rejects 32-bit ELF plugins (`EM_386`), and the
  `COMPONENT_PLUGIN_LINUX_IA32` component is removed.
- Autoupdate and About text: the `i386` strings are removed. Only `x86-64` (and
  the existing non-x86 values) remain.
- Build: the 32-bit `-march=i686` flags are removed from the quix GCC config.
  The unix crashlog import rule requires `__x86_64__`.
- Packaging (`platforms/paxage`): the package arch is always `x86_64`. The
  `i386` manifest targets and `pluginpath-*-i386.ini` files are removed. The
  Perl tests were switched to `x86_64` fixtures but could not be run here.

Left as is: Solaris `i386` checks, `CONTEXT_i386` constants in
`platforms/unix/tools/log2dmp.cpp` (parses 32-bit crash dumps), the vendored
libvpx and GStreamer headers, and the `ARCHITECTURE_IA32` and `THIRTY_TWO_BIT`
macros, which also cover x86-64.

## macOS: 64-bit plugins only

The 32-bit (QuickDraw/Carbon) plugin path is removed.

- `COMPONENT_PLUGIN_MAC_32` and its `module.components` entry are removed.
- `MacOpPluginLibrary` skips plugins that have no x86_64 slice, and
  `MacPosixBinarySelector` launches only `PluginWrapper64`.
- `MacOpPluginAdapter` uses the Cocoa and CoreGraphics models for every plugin.
