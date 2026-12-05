# Linux ARM64 standalone CMake port (Stage 1)

This directory holds the standalone CMake build for the Linux ARM64 (AArch64)
Release Debian package described in
[the Linux ARM64 guide](../../document/linux-arm64.md) and
[the reunify plan](../../document/reunify-plan.md). It builds natively on
AArch64 Linux with GCC and Ninja. Flower (`./flower`) and
`.github/workflows/linux-arm64.yml` are unchanged and remain the reference.
The port follows the Linux x64 port (`reunify/linux_x64`, reference commit
`c9b11870`); the differences are listed under
[ARM64 differences](#arm64-differences-from-the-linux-x64-port).

## Build

Requirements are the legacy job's packages (see
`.github/workflows/linux-arm64.yml`) plus CMake 3.28 or newer and Ninja. KDE4
and GStreamer stay disabled, as in the legacy command. The configure step
refuses a host that is not native AArch64 Linux, a generator other than Ninja,
a compiler other than GCC and a build type other than Release.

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
| `packages/` | `opera-next_12.15.9999_arm64.deb`, Paxage's repack bundle (`RB-opera-12.15-9999.aarch64.Linux.tar.xz`), `packages.list` and `timestamp(.d)`. |
| `evidence/` | Logs, inventories, comparisons and smoke-test results. `evidence/candidate/` keeps the exact legacy and CMake `.deb` files that were compared and smoke-tested, with `SHA256SUMS`. |

The canonical checkout is only read.

## How Flower maps to CMake

| Flower (`platforms/flower`, `platforms/quix`, `platforms/paxage`) | CMake |
| --- | --- |
| `hardcore.flow.py`, `00-hardcore.conf.py`, quix `hardcore.flow.py`, `product.flow.py` (generation) | `scripts/presto_setup.py`: syncs the snapshot, then runs the 21 `operasetup.py --only --generate_<step>` steps with Flower's arguments (`--outroot`, `--make --timestamp`, `--with-linenumbers -DOPERASETUP` and the global preprocessor flags), the `--selftest` pre-step, the compiler system-defines dump, the OpenSSL link and the hardcoded searches. A step re-runs under Flower's rule (timestamp missing or older than an input in its `.d` file, `$(wildcard)` included) or when the sync copied one of its inputs. A deleted generated file re-runs the step that produced it. |
| `compile.flow.py` `scanSources` | `presto_setup.py` applies the same selection to the jumbo `sources.*` lists with Flower's own `otree` module registry and writes `build/presto_setup/inventory.cmake`: 755 browser sources (123 `pch_jumbo`, 608 `pch`, 24 `nopch`), 106 plugin-wrapper, 9 + 9 GTK and 7 update-checker sources, in Flower's link order, generated copies preferred. |
| `00-gcc.conf.py`, `00-core.conf.py`, `default.py`, quix `flags`, `gcc`, `product`, `plugins`, `toolkits`, `autoupdatechecker` | `cmake/flower_gcc.cmake` ports the Release flags per binary and language (`-std=gnu++98 -fpermissive`, short `wchar_t`, signed `char`, no exceptions/RTTI, `-O3` with the disabled passes, `-ffunction-sections -fdata-sections`, `-fomit-frame-pointer -ggdb`, `-fpic` for the `.so` files, `-fexceptions` for the update checker, Release map files) and the defines, include paths and libraries, with `pkg-config` queried the way `util.PkgConfig` does. No architecture flag: the quix `gcc.conf.py` override adds `-m64` only on x86_64. Flags keep Flower's order and repetitions. |
| `precompiledHeader` | `cmake/products.cmake`: one custom command per binary and PCH group compiles `core/<stem>.h` into `build/obj/<binary>/core/<stem>.h.gch` with the binary's C++ flags; sources depend on their group's PCH. The update checker has none. |
| `linkBinary` | `cmake/products.cmake` (`opera`, `liboperagtk2.so`, `liboperagtk3.so`, `operapluginwrapper-native`, `opera_autoupdatechecker` in `build/bin`). No soname, no `-fPIC`/`-shared` defaults, no export define: CMake's toolchain defaults are cleared in `cmake/gcc_rules.cmake`. |
| quix `libvpx.flow.py` → `build/opera/unix/Makefile` | `cmake/libvpx.cmake` with `scripts/libvpx_setup.py`: the bundled Makefile runs in dry-run mode at configure time; on AArch64 its recipe configures libvpx with `--target=generic-gnu` (the portable C build) and libvpx's make still writes `vpx_config.h`, `vpx_config.c` and `vpx_rtcd.h`. CMake compiles the 70 C sources with the printed flags, archives `libvpx_g.a` in libvpx's member order and strips it to `libvpx.a` with libvpx's own command. There are no assembly sources; `libvpx_setup.py` fails if the dry run selects another target or prints an assembler command. |
| `locale.flow.py`, quix `locale.conf.py` | `cmake/resources.cmake`: `chrtblgen.py --little-endian` (AArch64 Linux is little-endian), `gettablelist.pl` and one `makelang.pl` call per language in `lang_list.txt`. |
| paxage `flow.py` `packageOS` | `stage` target → `scripts/stage.py`, which runs the unchanged `platforms/paxage/package` with Flower's arguments (`--arch aarch64`, which Paxage's `global.inc` maps to the Debian architecture `arm64`) plus `--clean never`, moves Paxage's staging tree to `stage/` and turns `timestamp.d` into the Ninja depfile. |

Differences in the generated commands, all without effect on the outputs:

- Paths are absolute (`out/release/source`, `out/release/build/...`) where
  Flower's are relative to the checkout (`modules/...`, `build/src`). The
  generated sources therefore differ only in path comments
  (`// Generated from ../../source/...`) and run timestamps.
- Ninja's `-MD -MT -MF` replaces `-MMD` on compile lines (PCH lines keep `-MMD`).
- The objects are listed on the link line instead of in a `@list` file;
  `libvpx.a` follows the objects as in Flower's list.
- Paxage gets `--clean never` so the staged tree survives for `stage/`.

## ARM64 differences from the Linux x64 port

| Area | Linux x64 | Linux ARM64 |
| --- | --- | --- |
| Host check | `x86_64` | `aarch64` (`CMAKE_HOST_SYSTEM_PROCESSOR`) |
| Code flags | Flower's list plus `-m64` | Flower's list; no architecture flag (quix `gcc.conf.py`) |
| libvpx | `x86_64-linux-gcc`: 82 C + 35 Yasm objects | `generic-gnu`: 70 C objects, no assembler step, no Yasm requirement in CMake |
| Paxage | `--arch x86_64` → `amd64`, `RB-*.x86_64.Linux.tar.xz` | `--arch aarch64` → `arm64`, `RB-*.aarch64.Linux.tar.xz` |
| Review gate | Debian `amd64`, ELF machine 62 | Debian `arm64`, ELF machine 183 in every packaged ELF file of both packages, ELF64 class |
| Evidence | package under `packages/` | also preserved with SHA-256 in `evidence/candidate/`, re-checked after all checks and before CI upload |

## Product change for AArch64

AArch64 is the only Linux target that uses the threaded OpPseudoThread
(`platforms/unix/product/tweaks.h`: no stack-switching implementation), and
its shutdown hung: `EcmaScriptModule::Destroy` deleted the cached idle
ECMAScript thread without joining it, and `pthread_cond_destroy` then waited
forever for the thread still parked on the condition (glibc 2.25 and later).
`modules/ecmascript/carakan/src/ecmascript_module.cpp` now joins the thread
before deleting it, as `OpPseudoThread::Thread::~Thread` does. Both the Flower
and the CMake build compile the fix; the x86_64 builds do not use this code.

The smoke sandbox resolves host names from `/etc/hosts` only. With Debian's
`hosts: ... resolve ...` glibc would ask systemd-resolved over its Unix socket,
outside the private network namespace, and the browser's start-up connections
would fail synchronously with `ENETUNREACH`. That path closes the socket
descriptor twice (`PosixSocket::Connect` and `~ConnectListener`, in
`platforms/posix/net/posix_socket.cpp`), which can close a descriptor another
thread has reused in between (libsystemd's resolver socket or glibc's netlink
socket), aborting the browser. This is an existing product bug on every Linux
target; it is not changed here.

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
scripts/verify.sh --legacy /path/leg --edit-port /path/cmake-edit/reunify/linux_arm64 \
  [--legacy-repeat /path/leg2] [--samelen-legacy /path/<65-character path>]
```

`legacy_build.sh` builds the Flower reference with the CI command in a clean
worktree of the same commit. `edit_workspace.sh` creates and builds a
disposable worktree with the current port. `verify.sh` rebuilds the main
workspace from clean and runs the review gate of
[the Linux ARM64 guide](../../document/linux-arm64.md), writing
`out/release/evidence/checks.txt`:

| Check | Script |
| --- | --- |
| Clean build and stage; canonical tree unchanged; `stage/` equals the package | `build.sh`, `verify.py stage` |
| No-op rebuild runs only the sync check and changes no file | `verify.py noop` |
| The compared packages are copied to `evidence/candidate/` with `SHA256SUMS`, and the sums still match after every check | `verify.sh` |
| Manifest edit, source edit, deleted jumbo unit, deleted generated header and deleted libvpx header each rebuild exactly what depends on them in one invocation, followed by a no-op | `verify.py edits` (disposable workspace) |
| Every compile, PCH, link and generator command equals Flower's after path normalization | `cmdlines.py` |
| Control fields, `Depends`, paths, types, modes, owners, link targets, ELF machine 183 and class in every ELF file, NEEDED/SONAME/RPATH, dynamic symbols, symbol versions; size and SHA-256 per file and package, with each hash difference classified | `compare_deb.py` |
| Both packages launched through `/usr/bin/opera-next` in a bubblewrap sandbox (package overlaid on `/usr`, private network, PID namespace, `/tmp` and Xvfb display, fresh `OPERA_PERSONALDIR`, host names from `/etc/hosts` only), same loopback page, JavaScript and layout assertions, then a clean exit on SIGTERM | `smoke.py`, `smoke_runner.py` |

The optional diagnostics classify hash differences: `--legacy-repeat` (a
second clean legacy build) shows what Flower itself does not reproduce, the
edit workspace's package serves as a second clean CMake build, and
`--samelen-legacy` (a legacy build from a checkout path as long as this
workspace's `out/release/source`) makes the absolute libvpx `__FILE__` strings
in the browser comparable byte for byte. With the default checkout location
(`.../presto/reunify/linux_arm64/out/release/source`) that length is the
length of the snapshot path, so the main legacy worktree can itself be placed
at a same-length path and passed as both `--legacy` and `--samelen-legacy`.

`toolchain.sh` records the host, compiler and dependency versions for each
build. `test_workflow_trigger.py` checks the workflow's branch and path
filters. `.github/workflows/linux-arm64-cmake.yml` runs the legacy build, the
presets and these checks on an `ubuntu-24.04-arm` runner for every change to
the port or to a mirrored product input, then checks the candidate hash and
uploads the preserved `.deb` with its `SHA256SUMS`.
