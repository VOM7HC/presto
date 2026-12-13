# Windows x64 standalone CMake port (Stage 1)

This directory holds the standalone CMake build for the Windows x64 Release
product described in [the reunify plan](../../document/reunify-plan.md). It
uses Visual Studio 2026 (the `Visual Studio 18 2026` generator, toolset v145)
and MSVC. The legacy MSBuild solution and `.github/workflows/windows-x64.yml`
are unchanged and remain the reference.

## Build

Requirements match the legacy job: Python 3.12+, Strawberry Perl with
`XML::Twig` (`C:\Strawberry`, which also provides `vsyasm.exe`), the 7-Zip CLI,
and vcpkg's `x64-windows-static` `curl[ssl]`, `openssl` and `zlib`. CMake 4.2 or
newer is required for the Visual Studio 2026 generator.

```powershell
$env:VCPKG_ROOT = 'C:\dev\vcpkg'          # or VCPKG_INSTALLATION_ROOT on CI
$env:PRESTO_7Z_DIR = 'C:\Program Files\7-Zip'
cmake --preset release                    # snapshot, legacy generators, inventory
cmake --build --preset release            # builds and runs the `stage` target
```

`scripts/build.ps1` runs the same two commands and records their logs and an
MSBuild binary log under `out/release/evidence/<label>`.

## Workspace

Everything the build writes stays in `out/release/` (ignored by Git):

| Directory | Contents |
| --- | --- |
| `source/` | Private snapshot of the canonical tracked files. The legacy generators (`operasetup.py`, `generate_hardcoded_searches.py`, `sourcessetup.py`, `vcxproj_update.py`), MIDL and the package builder write their source-relative outputs here. |
| `build/` | CMake cache, generated Visual Studio projects, objects, linked binaries (`build/bin/Release`) and the setup records (`build/presto_setup`). |
| `stage/` | The runnable product, laid out like the legacy `Release/` tree. |
| `evidence/` | Logs, binary logs, inventories, comparisons and smoke results. |

The canonical checkout is only read.

## How the legacy build maps to CMake

| Legacy | CMake |
| --- | --- |
| `operasetup.vcxproj`, CI Python steps, `OperaProjectFile.vcxproj` | `scripts/presto_setup.py`: at configure time it mirrors the tracked files into `source/`, runs the four CI generator commands there with the same arguments and exit-code rules, and converts the `Opera`, `plugin_wrapper` and `OperaMAPI` projects that `vcxproj_update.py` generates into `build/presto_setup/inventory.cmake` (compile items in project order, PCH group, `ALLOW_SYSTEM_INCLUDES`, `optimize_speed.txt` overrides). The `presto_sources` target repeats the sync at build time and re-runs the generators when a generator input changed or a recorded generated file is missing. |
| `Opera.vcxproj.template`, `plugin_wrapper…`, `OperaMAPI…` | `cmake/browser.cmake`, `cmake/helpers.cmake` |
| `desktop_starter.vcxproj` | `cmake/browser.cmake` (`desktop_starter`, output `Opera.exe`) |
| `IDL_files.vcxproj` | `cmake/idl.cmake` (MIDL custom commands with the legacy switches; each also depends on the project IDLs it imports, transitively) |
| `libvpx*.vcxproj`, `vsyasm.targets` | `cmake/libvpx.cmake` (each Yasm command also depends on the handwritten files it includes, such as `vpx_ports/x86_abi_support.asm` and `vpx_config.asm`) |
| `autoupdate_checker_vc2010.vcxproj`, `tinyxml_lib.vcxproj` | `cmake/autoupdate.cmake` |
| `BuildResources.vcxproj` → `buildresources.pl` | `stage` target → `scripts/stage.pl`, which drives the unchanged `package_builder.pm` with explicit directories |

Every Release|x64 compiler, librarian, linker, resource compiler, MIDL, Yasm
and MASM switch was ported from the legacy projects and checked against the
legacy build's MSBuild tracking logs (`scripts/cmdlines.py`). The only
remaining differences are introduced by the Visual Studio generator:

- `CMAKE_INTDIR="Release"` is added to every compile (no source uses it), and
  `_UNICODE`/`UNICODE` (`_MBCS` for TinyXML) appear twice.
- The resource compiler and MASM also receive the C/C++ definitions. The `.res`
  files are byte-identical to the legacy ones.
- Link lines keep the legacy library search order (project libraries, MSBuild's
  default import libraries, then libvpx). With policy CMP0156 OLD (needed to
  keep the legacy's repeated `advapi32.lib`) CMake repeats the import libraries
  that follow a static library; repeated import libraries resolve nothing new.
  Link directories also get a `$(Configuration)` variant, the update checker
  gets `/INCREMENTAL:NO` (its legacy link is not incremental either) and its
  `nothrownew.obj` moves to the end of the link line.
- The Yasm include directory for the generated offset tables is
  `build/libvpx_asm` instead of `msvc2010/Release/x64`.
- Object and output directories differ (`build/<target>.dir/Release`,
  `build/bin/Release`).

The library order matters: with the libvpx libraries ahead of the default
import libraries, `/OPT:ICF` folded 8 compiler-generated destructors
differently and the browser DLL's code grew by 128 bytes.

Binaries embed their source and PDB paths, so they cannot be compared byte for
byte with a build from another directory. Against the legacy build from
`C:\pw\leg`, `Opera.dll` is 512 bytes larger (20,988,416 vs 20,987,904) while
`.text` has the same size. WinDbg (`!dh`, `s -a`/`s -u`) finds three path
strings in `.rdata`: two libvpx `__FILE__` strings (`decodframe.c`,
`threading.c`, 48 characters longer each) and the PDB path in the CodeView
record (42 characters longer). With alignment padding after the PDB record (30
bytes) and before the export directory (8 bytes), `.rdata` grows by 176 bytes,
which crosses the 512-byte file alignment and adds one 0x200 block. `.reloc`
grows by 20 bytes within its existing raw size. The cdb outputs are in
`out/release/evidence/compare/windbg/`.

Against a legacy build compiled from
the same source path (`samepath_legacy.ps1`), all 327 staged files have equal
sizes and the five product PE files have equal section sizes, apart from the
PDB-path debug record. Their `.text` differs only in five RIP-relative
displacements to the data that follows that record.

## Verification

```powershell
pwsh scripts/legacy_build.ps1 -Worktree C:\pw\leg -Evidence out\release\evidence -VcpkgRoot C:\dev\vcpkg -SevenZipDir 'C:\Program Files\7-Zip'
pwsh scripts/verify.ps1 -LegacyWorktree C:\pw\leg
```

`legacy_build.ps1` builds the MSBuild reference from a clean worktree with the
CI command sequence. `verify.ps1` runs the acceptance checks of
[the migration document](../../document/cmake-migration.md) and writes
`out/release/evidence/checks.json`. `samepath_legacy.ps1` is a diagnostic that
builds the legacy product from the CMake snapshot path, to separate
path-dependent binary differences from build-definition differences.

`presto_scan_includes` (`cmake/helpers.cmake`) finds the `%include` and
`import` files at configure time. Their canonical copies are configure
dependencies, so editing one re-runs CMake, which refreshes the lists, and the
affected Yasm objects or MIDL outputs rebuild in the same build.

Build labels and legacy names must be single directory names. Recursive
deletes go through `Remove-PrestoTree`, which refuses paths outside their
workspace root or behind a junction or symbolic link.
`scripts/test_cleanup_guards.ps1` checks this on a disposable fixture.
`windows-x64-cmake.yml` runs the standalone and union comparison on manual dispatch.
Enable `fresh_legacy` to build a legacy reference on the same runner.
`union-cmake.yml` builds the six union presets on pushes to `master`.
