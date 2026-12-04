# macOS x64 standalone CMake port (Stage 1)

This directory holds the standalone CMake build of the macOS x64 Release
`Opera.app` and DMG described in [the macOS x64 guide](../../document/macos-x64.md)
and [the reunify plan](../../document/reunify-plan.md). It builds natively on
Intel macOS with Apple Clang and the CMake Xcode generator. The legacy Xcode
project (`platforms/mac/scripts/buildproject.py`) and
`.github/workflows/macos-x64.yml` are unchanged and remain the reference.

## Build

Requirements are the legacy job's (Xcode, `yasm`, Perl with XML::Twig in
`~/perl5` or `PERL5LIB`, `python3`) plus CMake 3.28 or newer.

```sh
cmake --preset release            # snapshot, legacy generators, inventory, settings, product project
cmake --build --preset release    # builds the `stage` target: Opera.app in stage/, DMG in packages/
```

`scripts/build.sh [--clean] LABEL` runs the same two commands with the legacy
job's environment (`PERL5LIB`, a `python` alias) and writes the logs and the
toolchain record to `out/release/evidence/LABEL/`.

## Workspace

Everything the build writes stays in `out/release/` (ignored by Git):

| Directory | Contents |
| --- | --- |
| `source/` | Private snapshot of the tracked product files (everything except `reunify/`, `.github/` and `document/`) as a fresh checkout lays them out (contents and timestamps from the working tree, symlinks as links, index modes under the umask), plus the two gitignored Resources plists the legacy job writes (`product/Resources/`). The legacy generators write their in-tree outputs here (`module.generated`, `src/generated/`, the source lists, `Opera.xcodeproj`, `build/scripts/`, `encoding.bin`). |
| `build/` | The driver's build tree: `presto_setup/` (sync and generator state, logs, `inventory.cmake`, `xcode-settings.cmake`, `libvpx.cmake`, stamps), `product/` (the product Xcode project, objects, PCHs), `libvpx/` (configured libvpx, objects, `libvpx.a`) and `products/Release` (the legacy `output/Release`: Opera.app being assembled, `Update.app`, `OperaUnstripped`, link maps). |
| `stage/` | The runnable `Opera.app`. |
| `packages/` | `Opera-macos-x64.dmg` and its `.sha256`. |
| `evidence/` | Logs, inventories, comparisons and smoke results. |

The canonical checkout is only read.

## How the legacy build maps to CMake

| Legacy (workflow, `prebuildscript.pl`, Xcode project) | CMake |
| --- | --- |
| `sourcessetup.py --ignore-missing-sources`, then `prebuildscript.pl … Release 0 x86_64`: `createdefaultfiles.pl`, `operasetup.py … --generate_pch` (from the products directory), `generate_hardcoded_searches.py`, `buildproject.py <root> project-skeleton.txt 0` | `scripts/presto_setup.py` runs the same commands with the same arguments in the snapshot. `operasetup.py` also gets `--timestamp`, whose dependency file decides when the pair re-runs; a missing generated file re-runs the chain. Every generator writes only changed files. |
| The Sources phases of the generated `Opera.xcodeproj` (plain sources, Mac filters, `component_*` membership) | `presto_setup.py` reads them from the project `buildproject.py` wrote into `inventory.cmake`: 3508 framework, 15 launcher and 123 plugin-wrapper sources in the legacy order (generated `g_message_*` sources included), so the link file lists keep the legacy order. Languages follow the extensions as in the legacy file references. |
| xcconfigs (`mainproject[Release]`, `OperaFramework`, `OperaApp`, `PluginWrapper64Release`, `Update`), the project's own target settings and the job's `ARCHS=x86_64 ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO` | `scripts/xcode_settings.py` flattens the Release settings of each target into `XCODE_ATTRIBUTE_*` properties (`xcode-settings.cmake`): prefix headers and their precompilation (`OperaApp.pch`, `OperaFramework.pch`, `PluginWrapper.pch`), search paths, defines, warnings, `-O3`, `-fshort-wchar`, 10.13, the export list, `@executable_path/../Frameworks` install name, weak GStreamer and Growl linkage, link maps, deployment postprocessing, output locations inside Opera.app. Xcode defaults that CMake's generator changes get the legacy values back. |
| Frameworks build phases (`libvpx.a` and the system frameworks) | `PRESTO_LINK_PHASE`, appended to `OTHER_LDFLAGS[arch=x86_64]`, where Xcode puts phase entries; the link commands keep the legacy order. (A CMake link phase would be sorted and would add the SDK framework directory to the search paths.) |
| `libvpx` legacy target: `make EXTRA_CFLAGS_OPTION= ARCHS=x86_64` (configure `x86_64-darwin12-gcc`, yasm, then libvpx's make) | `cmake/libvpx.cmake` and `scripts/libvpx_setup.py`: the bundled Makefile is dry-run at configure time (its recipe still configures libvpx); CMake runs the printed 82 compile and 35 yasm commands, `ar -rusc` and `cp libvpx_g.a libvpx.a` unchanged in `build/libvpx`. The legacy in-tree `tmp/` search path points there instead. |
| PreBuild: framework `Headers` with `EmBrowserInit.h`; OperaFramework ShellScript: `stripsymbols.pl` | `cmake/products.cmake`: the same `cp -f`/`ln -fs`; `stripsymbols.pl` as a POST_BUILD command of OperaFramework, which Xcode runs where the legacy script phase runs (after the link, before its Strip), once per link (`scripts/run_if_changed.py`). |
| `Update` target (resources and `Info.plist` only) | The same native target; Xcode skips the dummy source CMake gives a target without sources, so nothing is compiled or linked. |
| OperaApp ShellScript: `version.plist` (`gcc -E -P -traditional`), `strip_file.py`, `buildresources.pl` | `cmake/bundle.cmake` runs the three commands from the legacy project directory as a POST_BUILD command of OperaApp (after the link, before Xcode's Strip, so Update.app gets the unstripped launcher as in the legacy build) when a snapshot file, a generated file, the framework, the launcher, the plugin wrapper or an Info.plist changed. |
| Workflow: `ditto` + `Applications` link + `hdiutil create -volname Opera -format UDZO` | `scripts/stage.py` copies the assembled bundle to `stage/Opera.app` and runs `scripts/make_dmg.sh` (the workflow's commands) when the bundle changed. |

Differences without effect on the outputs: paths are under the snapshot and
the build tree; objects live in the product project's intermediate directories
(and same-named sources get other path-hash suffixes); the commands run from
`reunify/mac_x64/product` instead of `platforms/mac`; resource staging runs
only when an input changed instead of on every build.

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
names the objects of sources that share a base name within a target (24 here,
for example `MacOpFont.cpp` and `MacOpFont.mm`) after those IDs. An edit that
regenerates the product project (a manifest, the inventory, the settings, a
libvpx configure input) therefore also recompiles those 24 sources with
unchanged commands and relinks; the edit tests list them separately and fail on
any other unexpected compile.

## Verification

```sh
git worktree add --detach /path/legacy HEAD
scripts/legacy_build.sh /path/legacy out/release/evidence/legacy
scripts/edit_workspace.sh /path/edit
scripts/verify.sh --legacy /path/legacy --edit-port /path/edit/reunify/mac_x64
```

`legacy_build.sh` builds the legacy Xcode reference with the workflow's
commands in a clean worktree and packages its DMG the same way.
`edit_workspace.sh` creates and builds a disposable worktree with the current
port. `verify.sh` rebuilds the main workspace from clean and runs the review
gate of [the macOS x64 guide](../../document/macos-x64.md), writing
`out/release/evidence/checks.txt`:

| Check | Script |
| --- | --- |
| Clean build; candidate DMG SHA-256 recorded before any comparison and re-checked at the end; canonical tree unchanged; snapshot equals the tracked files (contents, modes, links) | `build.sh`, `verify.sh` |
| `stage/Opera.app` equals the assembled bundle and the DMG payload; `Applications` link | `verify.py stage` |
| Evaluated Xcode settings of the four targets equal the legacy ones (location, whitespace-only and inert differences listed) | `settings_diff.py` |
| Source inventory: same membership and order per target, generated message sources included | `verify.sh` |
| Every CompileC, ProcessPCH, Ld, Strip, Info.plist and resource command equals the legacy one after path normalization | `cmdlines.py` |
| Both DMGs mounted read-only: paths, types, modes, symlink targets, `Applications`, plist values, x86_64-only slices, file types, minimum OS, install names, libraries, rpaths, load commands, exports; size and SHA-256 per file and image, timestamp-only differences classified | `compare_dmg.py` |
| Both DMG payloads launched with separate `-pd` profiles; the same loopback page proves JavaScript and layout; the proof request comes from the launched process | `smoke.py` |
| No-op rebuild changes no file and runs no compile, link or copy task | `verify.py noop` |
| Manifest edit (new source), deleted generated source, source edit and deleted generated libvpx header each rebuild what depends on them in one invocation, followed by a no-op | `verify.py edits` (disposable workspace) |

`toolchain.sh` records the host, Xcode, SDK and tool versions for each build.
`.github/workflows/macos-x64-cmake.yml` runs all of this on `macos-15-intel`
for changes to the port, the legacy workflow or a mirrored product input, and
uploads the DMG whose hash was recorded before the comparison.
`test_workflow_trigger.py` checks that trigger.
