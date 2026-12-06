# Linux ARM64 standalone CMake port

Port `reunify/linux_arm64/` on native Ubuntu 24.04 AArch64 with GCC and Ninja. The legacy job uses `ubuntu-24.04-arm` and checks `uname -m` is `aarch64`. The ARM64 CMake build and paired runtime verification are pending. [Legacy workflow](../.github/workflows/linux-arm64.yml) · [Passing legacy run](https://github.com/VOM7HC/presto/actions/runs/47498975992)

## Architecture findings

Run the legacy reference in a clean workspace with the same dependencies as CI.

```sh
PYTHON=python3 ./flower -j "$(nproc)" --release --without-kde4 --without-gstreamer --package=deb
```

- Preserve Flower's generated jumbo source lists, PCH groups, native GCC flags, and enabled helpers. The Linux GCC override adds `-m64` only on x86-64. ARM64 uses the native AArch64 ABI and libvpx's portable `generic-gnu` build. Derive the ARM64 libvpx source and generated-header inventory from the native recipe. [Linux build graph](build-source-map.md#linux-build-graph) · [GCC architecture override](../platforms/quix/module.build/gcc.conf.py) · [libvpx target selection](../platforms/media_backends/libvpx/build/opera/unix/Makefile)
- Preserve the browser, GTK 2 and GTK 3 integrations, native plugin wrapper, and update checker. Reuse Paxage, which maps host `aarch64` to Debian `arm64`. Preserve the package's launcher wrapper, resource paths, permissions, and links. [Package architecture mapping](../platforms/paxage/global.inc) · [Linux x64 port guide](linux-x64.md)

The inspected historical `opera-next_12.15.9999_arm64.deb` at `a478ba9525` was 15,195,348 bytes with 488 payload entries and five AArch64 ELF files. Use a fresh paired ARM64 build for the review verdict. [Measured baseline](binary-parity.md)

## CMake workspace

Provide `release` configure and build presets and a `stage` target under `reunify/linux_arm64/`. CMake owns product compilation and linking. Reuse the legacy generation and packaging steps, with their writes confined to `out/release/`.

| Directory | Contents |
| --- | --- |
| `source/` | Private snapshot of canonical inputs, preserving applicable modes and symlinks |
| `build/` | Generated files, compiler outputs, and build intermediates |
| `stage/` | Staged Debian payload |
| `packages/` | Verified `opera-next_12.15.9999_arm64.deb` |
| `evidence/` | Exact commands, toolchain and dependency versions, inventories, comparisons, and smoke results |

Keep generated outputs out of Git. Keep workflow YAML in `.github/workflows/` and follow the [Stage 1.5 CI policy](reunify-plan.md#stage-15-switch-automatic-product-ci-to-standalone-cmake). Run legacy and CMake Release on the same native runner with matching inputs. Check clean staging, an unchanged rebuild, and same-invocation regeneration after a source manifest edit or missing generated file. Run edit tests in a disposable workspace and verify the canonical sources remain intact. [Workspace layout](reunify-plan.md#workspace-layout)

## Parity checks

1. Compare Debian control metadata, dependencies, paths, file types, permissions, owners, and symlink targets. Require the `arm64` control architecture and ELF machine 183 in all packaged ELF files. Compare dynamic interfaces, per-file and package sizes, and SHA-256 hashes. Explain material differences.
2. Launch each package through its installed `opera-next` wrapper on native ARM64 in an isolated Linux environment with a display and separate profiles. Require the same loopback JavaScript and layout assertions to pass.
3. Record the candidate package hash and upload the exact `.deb` used for comparison and smoke testing. Keep edit-test packages separate. Return the commit SHA, run evidence, commands, comparison, and smoke results. [Parity procedure](binary-parity.md)
