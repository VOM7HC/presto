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

## macOS 64-bit build notes

Status: the `OperaFramework` and `OperaApp` targets build and link (x86_64).
The app launches and renders pages. Quit was last verified clean before the
latest search-path debugging; re-check it. It is **not** a tested release:
no feature-level testing has been done, and several features are disabled or
stubbed (see below).

### Build

Requirements
- Xcode 16 (macOS SDK 15.1), Perl 5 with `XML::Twig` (installed into
  `~/perl5`), Python 3, yasm.
- `python` must be on PATH for the Xcode prebuild script (only `python3`
  exists on this machine). Use a shim:
  `ln -s "$(which python3)" <dir>/python` and prepend `<dir>` to PATH.

Commands (run from `platforms/mac`)

```bash
PERL5LIB=$HOME/perl5/lib/perl5 PATH=<shim-dir>:$PATH \
  xcodebuild -project Opera.xcodeproj -target OperaFramework -configuration Release \
  ARCHS=x86_64 ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO build

PERL5LIB=$HOME/perl5/lib/perl5 PATH=<shim-dir>:$PATH \
  xcodebuild -project Opera.xcodeproj -target OperaApp -configuration Release \
  ARCHS=x86_64 ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO build
```

Output: `output/Release/Opera.app`.

Run: `open -n output/Release/Opera.app` (optionally with a URL argument).

### Changes made for 64-bit / modern macOS

Build system
- `xcodeconfigs/mainproject.xcconfig`: x86_64, clang, macOS 10.13 target.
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
- libvpx: Darwin target pinned to x86_64; asm offsets rewritten for clang.
- OpenSSL: x86_64 build used by the autoupdate checker.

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
- No automated tests were run on the 64-bit build.
