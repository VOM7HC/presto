# Windows ARM64 standalone CMake port (Stage 1)

This directory holds the standalone CMake build for the Windows ARM64 Release
product described in [the ARM64 guide](../../document/win-arm64.md) and
[the reunify plan](../../document/reunify-plan.md). It builds on a native
Windows ARM64 host with Visual Studio 2026 (the `Visual Studio 18 2026`
generator, toolset `v145,host=ARM64`) and the ARM64-hosted ARM64 MSVC
(`Hostarm64/arm64/cl.exe`). The legacy MSBuild solution and
`.github/workflows/windows-arm64.yml` are unchanged and remain the reference.

## Build

Requirements match the legacy ARM64 job: a native Windows ARM64 machine,
Visual Studio 2026 with the ARM64 C++ tools, Python 3.12+, Strawberry Perl with
`XML::Twig` (`C:\Strawberry`), the 7-Zip CLI, and vcpkg's
`arm64-windows-static` `curl[ssl]`, `openssl` and `zlib`. CMake 4.2 or newer is
required for the Visual Studio 2026 generator (the copy bundled with Visual
Studio 2026 qualifies). Configure fails on a non-ARM64 host or with a compiler
other than `Hostarm64/arm64/cl.exe`.

```powershell
$env:VCPKG_ROOT = 'C:\dev\vcpkg'          # or VCPKG_INSTALLATION_ROOT on CI
$env:PRESTO_7Z_DIR = 'C:\Program Files\7-Zip'
cmake --preset release                    # snapshot, legacy generators, inventory
cmake --build --preset release            # builds and runs the `stage` target
```

`scripts/build.ps1` runs the same two commands and records their logs, an
MSBuild binary log, the OS and process architectures and the machine type of
every build tool under `out/release/evidence/<label>`. The scripts run in
Windows PowerShell 5.1, which is native ARM64 on Windows 11 ARM64; they refuse
to run under emulation.

## Workspace

Everything the build writes stays in `out/release/` (ignored by Git):

| Directory | Contents |
| --- | --- |
| `source/` | Private snapshot of the canonical tracked files. The legacy generators (`operasetup.py`, `generate_hardcoded_searches.py`, `sourcessetup.py`, `vcxproj_update.py`), MIDL and the package builder write their source-relative outputs here. |
| `build/` | CMake cache, generated Visual Studio projects, objects, linked binaries (`build/bin/Release`) and the setup records (`build/presto_setup`). |
| `stage/` | The runnable product, laid out like the legacy `Release/` tree. |
| `packages/` | Reserved; no package outputs yet (CI uploads the staged tree). |
| `evidence/` | Logs, binary logs, inventories, comparisons and smoke results. |

The canonical checkout is only read.

## How the legacy build maps to CMake

| Legacy (Release\|ARM64) | CMake |
| --- | --- |
| `operasetup.vcxproj`, CI Python steps, `OperaProjectFile.vcxproj` | `scripts/presto_setup.py`: at configure time it mirrors the tracked files into `source/`, runs the four CI generator commands there with the same arguments and exit-code rules, and converts the projects into `build/presto_setup/inventory.cmake`: the `Opera`, `plugin_wrapper` and `OperaMAPI` projects that `vcxproj_update.py` generates (compile items in project order, jumbo units, PCH group, `ALLOW_SYSTEM_INCLUDES`, `optimize_speed.txt` overrides), and the Release\|ARM64 items of the tracked `desktop_starter`, `libvpx`, `autoupdate_checker` and `tinyxml_lib` projects. It also checks that the solution's Release\|ARM64 mapping builds exactly the ported projects. The `presto_sources` target repeats the sync at build time and re-runs the generators when a generator input changed or a recorded generated file is missing. |
| `Opera.vcxproj.template`, `plugin_wrapper…`, `OperaMAPI…` | `cmake/browser.cmake`, `cmake/helpers.cmake` |
| `desktop_starter.vcxproj` | `cmake/browser.cmake` (`desktop_starter`, output `Opera.exe`) |
| `IDL_files.vcxproj` | `cmake/idl.cmake` (MIDL with `/env arm64` and the legacy switches; each command also depends on the project IDLs it imports, transitively) |
| `libvpx.vcxproj` | `cmake/libvpx.cmake`: the 75 ARM64 C sources, including the NEON variance and SAD kernels in `vp8/common/arm/neon/variance_arm64.c`; the x86 C files, Yasm items and the `libvpx_asm_offsets` / `libvpx_int_extract` helpers are x64-only and not built |
| `autoupdate_checker_vc2010.vcxproj`, `tinyxml_lib.vcxproj` | `cmake/autoupdate.cmake`, linking vcpkg's `arm64-windows-static` cURL, OpenSSL and zlib |
| `BuildResources.vcxproj` → `buildresources.pl` | `stage` target → `scripts/stage.pl`, which drives the unchanged `package_builder.pm` with explicit directories, `OPERA_WINDOWS_ARCH=arm64` and the `arm64` targets of `binaries_package_2010.xml`; it fails early when `7z.exe` is not on the packaging PATH |

ARM64 specifics carried over from the legacy evaluation:

- `windows-arm64.yml` builds with the global `WholeProgramOptimization=true`,
  which overrides libvpx's project-level `false`: every product object is
  compiled with `/GL`, libraries are created with `lib /LTCG`, and the links
  use `/LTCG` (not the `/LTCG:incremental` of the x64 build).
- The compiler receives `_ARM64_WINAPI_PARTITION_DESKTOP_SDK_AVAILABLE=1` from
  the MSBuild ARM64 platform, MIDL runs with `/env arm64`, and the update
  checker and TinyXML use the `ARM64` output directories.
- There are no MASM items: `crashlog_winx64.asm` (plugin wrapper, launcher) is
  x64-only, so `ASM_MASM` is not enabled and configure fails if a MASM item
  ever appears in the ARM64 inventory.
- The ECMAScript stack switch: `oppseudothread.h` maps `_M_ARM64` to
  `OPPSEUDOTHREAD_THREADED`, which selects the Win32-thread backend in
  `oppseudothread_win32.cpp`, compiled in the `es_oppseudothread_jumbo.cpp`
  unit. `verify.ps1` checks the `Win32Thread` symbols in both linker maps.
- Staging takes the ARM64 binaries and leaves out the x64-only payloads
  (`D3DCompiler_43.dll` from `adjunct/resources/extra/x64` and the
  `desktop_gstreamer/win64` DLLs); the `gstreamer/` folder keeps only its
  license and readme, as in the legacy stage.

Every Release|ARM64 compiler, librarian, linker, resource compiler and MIDL
switch was ported from the legacy projects and checked against the legacy
build's MSBuild tracking logs (`scripts/cmdlines.py`). The remaining
differences come from the Visual Studio generator:

- `CMAKE_INTDIR="Release"` is added to every compile (no source uses it), and
  `_UNICODE`/`UNICODE` (`_MBCS` for TinyXML) appear twice.
- The resource compiler also receives the C/C++ definitions. The `.res` files
  are byte-identical to the legacy ones.
- Link lines keep the legacy library search order (project libraries, MSBuild's
  default import libraries, then libvpx). With policy CMP0156 OLD (needed to
  keep the legacy's repeated `advapi32.lib`) CMake repeats the import libraries
  that follow a static library; repeated import libraries resolve nothing new.
  Link directories also get a `$(Configuration)` variant, the update checker
  gets `/INCREMENTAL:NO` and its `nothrownew.obj` moves to the end of the link
  line; TinyXML is linked by path instead of through `/LIBPATH`.
- Object and output directories differ (`build/<target>.dir/Release`,
  `build/bin/Release`, `build/Release/libvpx.lib`,
  `build/autoupdate_lib/Release/tinyxml.lib`).

## Measured comparison

Legacy and CMake were built at `663d5f7a` on the same native ARM64 host
(Snapdragon 8cx Gen 2, Windows 11 26300) with Visual Studio 18.6.1, MSVC
14.51.36231 (cl 19.51.36244), Windows SDK 10.0.26100.0, Python 3.14.4 (ARM64),
Strawberry Perl 5.42.3 with XML::Twig 3.54, 7-Zip 26.06 (ARM64) and vcpkg
`2f8bf7a5` (`arm64-windows-static` curl 8.23.0, openssl 3.6.5, zlib 1.4; the
same `.lib` hashes for both builds). Both staged trees have 314 files and
48,820,110 bytes, and every file has the same size:

| Class | Files |
| --- | ---: |
| SHA-256 identical | 246 |
| `.lng`, differing only in the makelang `; Created on` line | 61 |
| ZIPs with the same entry names, sizes and CRCs (archive metadata differs) | 2 |
| PE files with the same size, machine (`0xAA64`), imports and named exports | 5 |

In the five PE files all section sizes are equal except `.rdata`, which grows
by 160 bytes in `Opera.dll` and 32 bytes in `OperaMAPI.dll` and
`opera_plugin_wrapper.exe`, within the existing file alignment. Those binaries
embed absolute paths: the PDB path in the CodeView record, and in `Opera.dll`
also the libvpx `__FILE__` strings of `decodframe.c` and `threading.c`. The
CMake paths (`D:\Project\presto\reunify\windows_arm64\out\release\...`) are
longer than the legacy worktree's (`C:\pw\a64\leg\...`). `opera.exe` and the
update checker have identical `.text`; the browser DLL, MAPI DLL and plugin
wrapper have equal-sized `.text` with different bytes, as expected when the
data their code addresses moves.

`samepath_legacy.ps1` confirms this: legacy MSBuild rebuilt from the CMake
snapshot path (`evidence/legacy-samepath`) differs from the `C:\pw\a64\leg`
reference by +176/+48/+48 bytes of `.rdata`, the same kind of shift. Against
that same-path build, CMake has equal section sizes except `.rdata`, which is
16 bytes shorter in the three binaries because the PDB path in
`build\bin\Release` is shorter than `source\VS_Output_ARM64\Release`. Their
`.text` differs in only 5 or 6 isolated bytes (no run longer than 2 bytes),
and `.pdata` only in short runs; these are references to the data behind that
record. `opera.exe` and the update checker differ only in 2 bytes of `.rdata`
(the debug directory).

## Verification

```powershell
git -c core.hooksPath=C:/pw/a64/nohooks worktree add --detach C:\pw\a64\leg HEAD
powershell -File scripts/legacy_build.ps1 -Worktree C:\pw\a64\leg -Evidence out\release\evidence -VcpkgRoot C:\dev\vcpkg -SevenZipDir 'C:\Program Files\7-Zip'
powershell -File scripts/verify.ps1 -LegacyWorktree C:\pw\a64\leg -EditWorkspace C:\pw\a64\edit -VcpkgRoot C:\dev\vcpkg -SevenZipDir 'C:\Program Files\7-Zip'
```

The legacy worktree is created with Git hooks disabled, because the
repository's `post-checkout` hook would run the generators in it.
`legacy_build.ps1` builds the MSBuild reference there with the
`windows-arm64.yml` command sequence and the native ARM64 MSBuild.
`verify.ps1` then runs the acceptance checks on the same host and writes
`out/release/evidence/checks.json`:

- native ARM64 OS and build processes, clean configure + build + stage;
- the Release|ARM64 item inventory against the legacy worktree's;
- staged required files, PE machine `0xAA64` for every staged EXE and DLL and
  for every EXE/DLL in `build/bin/Release`, no x64-only payloads, `7z t` on the
  skin and dictionary ZIPs;
- `dumpbin /headers` (native `Hostarm64/arm64`) on every library, with the
  legacy workflow's three library roots as the reference;
- byte-identical `.res` files and matching command lines;
- an unchanged rebuild that compiles, links and stages nothing;
- edit tests in a disposable worktree (`scripts/edit_workspace.ps1`): deleted
  generated sources, and a source manifest edit, are regenerated and built in
  the same `cmake --build` invocation; the workspace's canonical tree is
  fingerprinted before and after;
- the canonical checkout fingerprinted before and after;
- the legacy comparison (paths, sizes, SHA-256, PE headers, sections, imports
  and exports, ZIP entries);
- the Win32-thread stack switch in both linker maps;
- the loopback JavaScript and layout smoke test of both staged browsers, each
  with its own `-pd` profile;
- `evidence/cmake/stage`, the copy of the clean stage that the comparison and
  smoke test use (and that CI uploads), has the same digest before and after.

`samepath_legacy.ps1` is a diagnostic that builds the legacy product from the
CMake snapshot path, to separate path-dependent binary differences from
build-definition differences.

`presto_scan_includes` (`cmake/helpers.cmake`) finds the MIDL `import` files at
configure time. Their canonical copies are configure dependencies, so editing
one re-runs CMake, which refreshes the lists, and the affected MIDL outputs
rebuild in the same build (`scripts/test_include_tracking.ps1`).

Build labels and legacy names must be single directory names. Recursive
deletes go through `Remove-PrestoTree`, which refuses paths outside their
workspace root or behind a junction or symbolic link.
`scripts/test_cleanup_guards.ps1` checks this on a disposable fixture, and
`scripts/test_workflow_trigger.py` checks that the CI trigger covers exactly
the mirrored product inputs and the port.

## CI

`.github/workflows/windows-arm64-cmake.yml` runs on the `windows-11-vs2026-arm`
runner. It builds the legacy reference in a hook-free worktree and the CMake
candidate on the same runner with the same vcpkg packages, runs `verify.ps1`
(the edit tests only on a manual run with `edit_tests`), and uploads
`evidence/cmake/stage`, the exact stage that was compared and smoke-tested,
together with the evidence.
