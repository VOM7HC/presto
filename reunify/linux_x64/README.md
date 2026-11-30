# Linux x64 standalone CMake port (Stage 1)

This directory holds the standalone CMake build for the Linux x64 Release
Debian package described in [the Linux x64 guide](../../document/linux-x64.md)
and [the reunify plan](../../document/reunify-plan.md). It builds natively on
x86_64 Linux with GCC and Ninja. Flower (`./flower`) and
`.github/workflows/linux-x64.yml` are unchanged and remain the reference.

## Build

Requirements are the legacy job's packages (see
`.github/workflows/linux-x64.yml`) plus CMake 3.28 or newer and Ninja. KDE4
and GStreamer stay disabled, as in the legacy command.

```sh
cmake --preset release            # snapshot, Flower generation steps, inventory, libvpx configuration
cmake --build --preset release    # builds and runs the `stage` target
```

`scripts/build.sh [--clean] LABEL [-- ninja args]` runs the same two commands
and writes the logs, the toolchain record and `compile_commands.json` to
`out/release/evidence/LABEL/`.

## Workspace

Everything the build writes stays in `out/release/` (ignored by Git):

| Directory | Contents |
| --- | --- |
| `source/` | Private snapshot of the tracked product files (everything except `reunify/`, `.github/` and `document/`), laid out as a fresh checkout: contents and timestamps from the working tree, symlinks as links, permission bits from the index mode under the current umask. The generators' source-relative output (`local-tweaks.h`) lands here. |
| `build/` | The CMake build tree. Like Flower's build root it has `src/` (generated sources and the jumbo/PCH source lists), `etc/` (language files, `chartables.bin`, `encoding.bin`), `bin/` (the five binaries and their map files), `obj/<binary>/core/*.h.gch` (PCH) and `libvpx/`. CMake's objects are under `product/<id>/`, the setup state and logs under `presto_setup/`. |
| `stage/` | The Debian tree Paxage staged (`DEBIAN/` and `usr/`). |
| `packages/` | `opera-next_12.15.9999_amd64.deb`, Paxage's repack bundle, `packages.list` and `timestamp(.d)`. |
| `evidence/` | Logs, inventories, comparisons and smoke-test results. |

The canonical checkout is only read.

## How Flower maps to CMake

| Flower (`platforms/flower`, `platforms/quix`, `platforms/paxage`) | CMake |
| --- | --- |
| `hardcore.flow.py`, `00-hardcore.conf.py`, quix `hardcore.flow.py`, `product.flow.py` (generation) | `scripts/presto_setup.py`: syncs the snapshot, then runs the 21 `operasetup.py --only --generate_<step>` steps with Flower's arguments (`--outroot`, `--make --timestamp`, `--with-linenumbers -DOPERASETUP` and the global preprocessor flags), the `--selftest` pre-step, the compiler system-defines dump, the OpenSSL link and the hardcoded searches. A step re-runs under Flower's rule (timestamp missing or older than an input in its `.d` file, `$(wildcard)` included) or when the sync copied one of its inputs. A deleted generated file re-runs the step that produced it. |
| `compile.flow.py` `scanSources` | `presto_setup.py` applies the same selection to the jumbo `sources.*` lists with Flower's own `otree` module registry and writes `build/presto_setup/inventory.cmake`: 755 browser sources (123 `pch_jumbo`, 608 `pch`, 24 `nopch`), 106 plugin-wrapper, 9 + 9 GTK and 7 update-checker sources, in Flower's link order, generated copies preferred. |
| `00-gcc.conf.py`, `00-core.conf.py`, `default.py`, quix `flags`, `gcc`, `product`, `plugins`, `toolkits`, `autoupdatechecker` | `cmake/flower_gcc.cmake` ports the Release flags per binary and language (`-std=gnu++98 -fpermissive`, short `wchar_t`, no exceptions/RTTI, `-O3` with the disabled passes, `-ffunction-sections -fdata-sections`, `-fomit-frame-pointer -ggdb`, `-m64`, `-fpic` for the `.so` files, `-fexceptions` for the update checker, Release map files) and the defines, include paths and libraries, with `pkg-config` queried the way `util.PkgConfig` does. Flags keep Flower's order and repetitions. |
| `precompiledHeader` | `cmake/products.cmake`: one custom command per binary and PCH group compiles `core/<stem>.h` into `build/obj/<binary>/core/<stem>.h.gch` with the binary's C++ flags; sources depend on their group's PCH. The update checker has none. |
| `linkBinary` | `cmake/products.cmake` (`opera`, `liboperagtk2.so`, `liboperagtk3.so`, `operapluginwrapper-native`, `opera_autoupdatechecker` in `build/bin`). No soname, no `-fPIC`/`-shared` defaults, no export define: CMake's toolchain defaults are cleared in `cmake/gcc_rules.cmake`. |
| quix `libvpx.flow.py` → `build/opera/unix/Makefile` | `cmake/libvpx.cmake` with `scripts/libvpx_setup.py`: the bundled Makefile runs in dry-run mode at configure time; its recipe still configures libvpx (`x86_64-linux-gcc`) and libvpx's make still writes its generated headers. CMake compiles the 82 C sources with the printed flags, assembles the 35 Yasm sources, archives `libvpx_g.a` in libvpx's member order and strips it to `libvpx.a` with libvpx's own command. |
| `locale.flow.py`, quix `locale.conf.py` | `cmake/resources.cmake`: `chrtblgen.py`, `gettablelist.pl` and one `makelang.pl` call per language in `lang_list.txt`. |
| paxage `flow.py` `packageOS` | `stage` target → `scripts/stage.py`, which runs the unchanged `platforms/paxage/package` with Flower's arguments plus `--clean never`, moves Paxage's staging tree to `stage/` and turns `timestamp.d` into the Ninja depfile. |

Differences in the generated commands, all without effect on the outputs:

- Paths are absolute (`out/release/source`, `out/release/build/...`) where
  Flower's are relative to the checkout (`modules/...`, `build/src`). The
  generated sources therefore differ only in path comments
  (`// Generated from ../../source/...`) and run timestamps.
- Ninja's `-MD -MT -MF` replaces `-MMD` on compile lines (PCH lines keep `-MMD`).
- The objects are listed on the link line instead of in a `@list` file;
  `libvpx.a` follows the objects as in Flower's list.
- Paxage gets `--clean never` so the staged tree survives for `stage/`.

## Incremental builds

`presto_sources` runs at the start of every build. It re-syncs the snapshot
and re-runs out-of-date generation steps. Every snapshot file and generated
file is one of its byproducts, so Ninja restats them: a file the check copies
or regenerates rebuilds its dependents in the same invocation, and a no-op
build rewrites nothing. Canonical inventory inputs (the `module.sources`
files and other inputs of the `sources` and `protobuf` steps, the module
registries, the hardcore scripts) and libvpx's build inputs and generated
headers are CMake configure dependencies, so editing a manifest or deleting a
libvpx header reconfigures before the build continues.

Paxage installs source files into its staging tree as hard links and sets
their permissions there, so packaging changes the mode of the snapshot copies
(the legacy build does the same to its checkout). The next sync replaces those
files with fresh copies in the checkout mode; their contents and timestamps
are unchanged, so nothing is regenerated or rebuilt.

## Verification

```sh
git worktree add --detach /path/leg HEAD
scripts/legacy_build.sh /path/leg out/release/evidence/legacy
scripts/edit_workspace.sh /path/cmake-edit
scripts/verify.sh --legacy /path/leg --edit-port /path/cmake-edit/reunify/linux_x64 \
  [--legacy-repeat /path/leg2] [--samelen-legacy /path/<54-character path>]
```

`legacy_build.sh` builds the Flower reference with the CI command in a clean
worktree of the same commit. `edit_workspace.sh` creates and builds a
disposable worktree with the current port. `verify.sh` rebuilds the main
workspace from clean and runs the review gate of
[the Linux x64 guide](../../document/linux-x64.md), writing
`out/release/evidence/checks.txt`:

| Check | Script |
| --- | --- |
| Clean build and stage; canonical tree unchanged; `stage/` equals the package | `build.sh`, `verify.py stage` |
| No-op rebuild runs only the sync check and changes no file | `verify.py noop` |
| Manifest edit, source edit, deleted jumbo unit, deleted generated header and deleted libvpx header each rebuild exactly what depends on them in one invocation, followed by a no-op | `verify.py edits` (disposable workspace) |
| Every compile, PCH, link and generator command equals Flower's after path normalization | `cmdlines.py` |
| Control fields, `Depends`, paths, types, modes, owners, link targets, ELF machine, NEEDED/SONAME/RPATH, dynamic symbols, symbol versions; size and SHA-256 per file and package, with each hash difference classified | `compare_deb.py` |
| Both packages launched through `/usr/bin/opera-next` in a bubblewrap sandbox (package overlaid on `/usr`, private network, PID namespace, `/tmp` and Xvfb display, fresh `OPERA_PERSONALDIR`), same loopback page, JavaScript and layout assertions | `smoke.py`, `smoke_runner.py` |

The optional diagnostics classify hash differences: `--legacy-repeat` (a
second clean legacy build) shows what Flower itself does not reproduce, the
edit workspace's package serves as a second clean CMake build, and
`--samelen-legacy` (a legacy build from a checkout path as long as this
workspace's `out/release/source`) makes the absolute libvpx `__FILE__` strings
in the browser comparable byte for byte.

`toolchain.sh` records the host, compiler and dependency versions for each
build. `.github/workflows/linux-x64-cmake.yml` runs the legacy build, the
presets and these checks on an `ubuntu-24.04` runner for every change to the
port or to a mirrored product input.
