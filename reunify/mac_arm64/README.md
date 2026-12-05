# macOS ARM64 standalone CMake port (Stage 1)

This directory holds the standalone CMake build of the macOS ARM64 Release
`Opera.app` and DMG described in [the macOS ARM64 guide](../../document/macos-arm64.md)
and [the reunify plan](../../document/reunify-plan.md). It builds natively on
Apple silicon with Apple Clang and the CMake Xcode generator: a thin `arm64`
Release with the macOS 11.0 deployment target. The legacy Xcode project
(`platforms/mac/scripts/buildproject.py`) and `.github/workflows/macos-arm64.yml`
are unchanged and remain the reference. The structure follows the macOS x64 port
(`../mac_x64`); this README lists what differs for ARM64 and repeats what a
reader needs on its own.

## Build

Requirements are the legacy job's (Xcode, Perl with XML::Twig in `~/perl5` or
`PERL5LIB`, `python3`) plus CMake 3.28 or newer. The legacy job also installs
`yasm`; the ARM64 libvpx assembles nothing, so the port uses it only if the
libvpx dry run ever prints a yasm command.

```sh
cmake --preset release            # snapshot, legacy generators, inventory, settings, product project
cmake --build --preset release    # builds the `stage` target: Opera.app in stage/, DMG in packages/
```

`scripts/build.sh [--clean] LABEL` runs the same two commands with the legacy
job's environment (`PERL5LIB`, a `python` alias) and writes the logs and the
toolchain record to `out/release/evidence/LABEL/`. CMake refuses a non-arm64
host, a translated (Rosetta) CMake, another generator or compiler, and any
architecture or deployment target other than `arm64` and `11.0`.

## Workspace

Everything the build writes stays in `out/` (ignored by Git), the Release
workspace in `out/release/`:

| Directory | Contents |
| --- | --- |
| `source/` | Private snapshot of the tracked product files (everything except `reunify/`, `.github/` and `document/`) as a fresh checkout lays them out (contents and timestamps from the working tree, symlinks as links, index modes under the umask), plus the two gitignored Resources plists the legacy job writes (`product/Resources/`). The legacy generators write their in-tree outputs here (`module.generated`, `src/generated/`, the source lists, `Opera.xcodeproj`, `build/scripts/`, `encoding.bin`). |
| `build/` | The driver's build tree: `presto_setup/` (sync and generator state, logs, `inventory.cmake`, `xcode-settings.cmake`, `libvpx.cmake`, stamps), `product/` (the product Xcode project, objects, PCHs), `libvpx/` (configured libvpx, objects, `libvpx.a`) and `products/Release` (the legacy `output/Release`: Opera.app being assembled, `Update.app`, `OperaUnstripped`, link maps). |
| `stage/` | The runnable `Opera.app`. |
| `packages/` | `Opera-macos-arm64.dmg` and its `.sha256`. |
| `evidence/` | Logs, inventories, comparisons and smoke results. |

The canonical checkout is only read. Local verification keeps its Git worktrees
(the legacy reference and the disposable edit workspace) in `out/worktrees/`:
a path without symlinks, because `operasetup.py` compares the source root the
Xcode PreBuild phase passes with its resolved path, which fails under
`/tmp` (`/private/tmp`).

## How the legacy build maps to CMake

| Legacy (workflow, `prebuildscript.pl`, Xcode project) | CMake |
| --- | --- |
| `sourcessetup.py --ignore-missing-sources` (exit 0 or 2), then `prebuildscript.pl … Release 0 arm64`: `createdefaultfiles.pl`, `operasetup.py … --generate_pch` (from the products directory), `generate_hardcoded_searches.py`, `buildproject.py <root> project-skeleton.txt 0` | `scripts/presto_setup.py` runs the same commands with the same arguments in the snapshot, before any target inventory is read. `operasetup.py` also gets `--timestamp`, whose dependency file decides when the pair re-runs; a missing generated file re-runs the chain. Every generator writes only changed files. |
| The Sources phases of the generated `Opera.xcodeproj` (plain sources, Mac filters, `component_*` membership) | `presto_setup.py` reads them from the project `buildproject.py` wrote into `inventory.cmake`: 3508 framework, 15 launcher and 123 plugin-wrapper sources in the legacy order (generated `g_message_*` sources included), so the link file lists keep the legacy order. Languages follow the extensions as in the legacy file references. |
| xcconfigs (`mainproject[Release]`, `OperaFramework`, `OperaApp`, `PluginWrapper64Release`, `Update`), the project's own target settings and the job's `ARCHS=arm64 ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO` | `scripts/xcode_settings.py` flattens the Release settings of each target into `XCODE_ATTRIBUTE_*` properties (`xcode-settings.cmake`): prefix headers and their precompilation (`OperaApp.pch`, `OperaFramework.pch`, `PluginWrapper.pch`), search paths, defines, warnings, `-O3`, `-fshort-wchar`, `MACOSX_DEPLOYMENT_TARGET` 10.13 with the `[arch=arm64]` value 11.0 that this build evaluates, the export list, `@executable_path/../Frameworks` install name, weak GStreamer linkage, link maps, deployment postprocessing, output locations inside Opera.app. Conditional settings stay conditional, so `OTHER_LDFLAGS[arch=x86_64]` (Growl) is carried over and does not apply. Xcode defaults that CMake's generator changes get the legacy values back. |
| Frameworks build phases (`libvpx.a` and the system frameworks) | `PRESTO_LINK_PHASE`, appended to `OTHER_LDFLAGS[arch=arm64]`, where Xcode puts phase entries; the link commands keep the legacy order. (A CMake link phase would be sorted and would add the SDK framework directory to the search paths.) |
| `libvpx` legacy target: `make EXTRA_CFLAGS_OPTION= ARCHS=arm64` (configure `generic-gnu` with `-arch arm64 -mmacosx-version-min=11.0`, then libvpx's make) | `cmake/libvpx.cmake` and `scripts/libvpx_setup.py`: the bundled Makefile is dry-run at configure time (its recipe still configures libvpx); CMake runs the printed 70 C compiles (no assembly for generic-gnu), `ar -rusc` and `cp libvpx_g.a libvpx.a` unchanged in `build/libvpx`. The legacy in-tree `tmp/` search path points there instead. |
| PreBuild: framework `Headers` with `EmBrowserInit.h`; OperaFramework ShellScript: `stripsymbols.pl` | `cmake/products.cmake`: the same `cp -f`/`ln -fs`; `stripsymbols.pl` as a POST_BUILD command of OperaFramework, which Xcode runs where the legacy script phase runs (after the link, before its Strip), once per link (`scripts/run_if_changed.py`). |
| `Update` target (resources and `Info.plist` only) | The same native target; Xcode skips the dummy source CMake gives a target without sources, so nothing is compiled or linked. |
| OperaApp ShellScript: `version.plist` (`gcc -E -P -traditional`), `strip_file.py`, `buildresources.pl … Release arm64` | `cmake/bundle.cmake` runs the three commands from the legacy project directory as a POST_BUILD command of OperaApp (after the link, before Xcode's Strip, so Update.app gets the unstripped launcher as in the legacy build) when a snapshot file, a generated file, the framework, the launcher, the plugin wrapper or an Info.plist changed. With `arm64`, `buildresources.pl` thins the 32 GStreamer libraries and plugins to arm64 and removes Growl.framework and its registration ticket instead of staging them. |
| Notifications | Nothing to port: `platforms/mac/pi/MacOpNotifier.mm` compiles the Cocoa notification path for `__arm64__`; the Growl headers are still included, but nothing links Growl. |
| Workflow: `ditto` + `Applications` link + `hdiutil create -volname Opera -format UDZO` | `scripts/stage.py` copies the assembled bundle to `stage/Opera.app` and runs `scripts/make_dmg.sh` (the workflow's commands, including its arm64 launcher check) when the bundle changed. |

Differences without effect on the outputs: paths are under the snapshot and
the build tree; objects live in the product project's intermediate directories
(and same-named sources get other path-hash suffixes); the commands run from
`reunify/mac_arm64/product` instead of `platforms/mac`; resource staging runs
only when an input changed instead of on every build.

Neither build signs with an identity (`CODE_SIGNING_ALLOWED=NO`). Apple silicon
only runs signed arm64 code; the linker signs every arm64 image ad hoc
(`linker-signed`), and the stripped and thinned images keep a valid signature.
`codesign --verify --strict` reports the three bundle main executables
(launcher, plugin wrapper, updater) as lacking sealed resources, in both builds;
that does not stop them from running. `compare_dmg.py` requires the signature
kind to match and fails if an image verifies in the legacy DMG but not in the
CMake one.

## Two projects and incremental builds

Xcode cannot reload a project it is building, so a manifest edit that CMake
regenerates mid-build would only build new sources in the next invocation. The
driver project (this directory) therefore keeps the product targets in a
second CMake-generated Xcode project (`product/`). Its `presto_product` step
(`scripts/product_build.py`) re-syncs the snapshot and re-runs out-of-date
generators, runs CMake's own regeneration rule for the product project
(`CMakeScripts/ReRunCMake.make`) before xcodebuild loads it — also when a
configure input was deleted — and then builds it with a clean environment; its
full log goes to `presto_setup/logs/product-build.log`. `stage` then stages and
packages only when the bundle's content digest changed. An unchanged build
rewrites nothing.

CMake's Xcode generator assigns new object IDs on every regeneration, and Xcode
names the objects of sources that share a base name within a target (for
example `MacOpFont.cpp` and `MacOpFont.mm`) after those IDs. An edit that
regenerates the product project (a manifest, the inventory, the settings, a
libvpx configure input) therefore also recompiles those sources with
unchanged commands and relinks; the edit tests list them separately and fail on
any other unexpected compile.

## Verification

```sh
git worktree add --detach "$PWD/out/worktrees/legacy" HEAD
scripts/legacy_build.sh out/worktrees/legacy out/release/evidence/legacy
scripts/edit_workspace.sh "$PWD/out/worktrees/edit"
scripts/verify.sh --legacy out/worktrees/legacy --edit-port out/worktrees/edit/reunify/mac_arm64
```

`legacy_build.sh` builds the legacy Xcode reference with the workflow's
commands in a clean worktree on the same host and packages its DMG the same
way. `edit_workspace.sh` creates and builds a disposable worktree with the
current port; its DMGs stay in its own `out/`. `verify.sh` rebuilds the main
workspace from clean and runs the review gate of
[the macOS ARM64 guide](../../document/macos-arm64.md), writing
`out/release/evidence/checks.txt`:

| Check | Script |
| --- | --- |
| Clean build; candidate DMG SHA-256 recorded before any comparison and re-checked at the end; canonical tree unchanged; snapshot equals the tracked files (contents, modes, links) | `build.sh`, `verify.sh` |
| `stage/Opera.app` equals the assembled bundle and the DMG payload; `Applications` link | `verify.py stage` |
| Evaluated Xcode settings of the four targets equal the legacy ones (location, whitespace-only and inert differences listed) | `settings_diff.py` |
| Source inventory: same membership and order per target, generated message sources included | `verify.sh` |
| Every CompileC, ProcessPCH, Ld, Strip, Info.plist and resource command equals the legacy one after path normalization | `cmdlines.py` |
| Both DMGs mounted read-only: paths, types, modes, symlink targets, `Applications`, UDZO format, plist values, arm64-only slices, file types, minimum OS (11.0 for the launcher, framework, plugin wrapper and updater; the Info.plist's 10.13 workflow placeholder reported beside it), install names, libraries, rpaths, load commands, exports, code signatures, no Growl; size and SHA-256 per file and image, timestamp-only differences classified | `compare_dmg.py` |
| Both DMG payloads launched with separate `-pd` profiles; the same loopback page proves JavaScript and layout; the proof request comes from the launched process | `smoke.py` |
| No-op rebuild changes no file and runs no compile, link or copy task | `verify.py noop` |
| Manifest edit (new source), deleted generated source, source edit and deleted generated libvpx header each rebuild what depends on them in one invocation, followed by a no-op | `verify.py edits` (disposable workspace) |

`toolchain.sh` records the host, Xcode, SDK and tool versions for each build.
`.github/workflows/macos-arm64-cmake.yml` runs all of this on `macos-15`
(Apple silicon) for changes to the port, the legacy workflow or a mirrored
product input, and uploads the DMG whose hash was recorded before the
comparison. `test_workflow_trigger.py` checks that trigger. The universal build
is a separate check.
