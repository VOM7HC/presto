# Linux x64 standalone CMake port

The Stage 1 project belongs in `reunify/linux_x64/`. Build on native x86_64 Ubuntu 24.04 with GCC and Ninja. The existing Flower job provides the reference. The CMake port and its parity checks are pending. [Two-stage plan](reunify-plan.md) · [Legacy workflow](../.github/workflows/linux-x64.yml)

## Legacy build and package

Use the dependencies listed in the legacy workflow and record their versions. In a clean workspace, run the same command as CI.

```sh
PYTHON=python3 ./flower -j "$(nproc)" --release --without-kde4 --without-gstreamer --package=deb
```

Flower generates product sources and PCH inputs, compiles the configured jumbo source groups and helper targets, links the browser, then passes the binaries and resources to Paxage. The x64 path uses `-m64` and libvpx's `x86_64-linux-gcc` target. The package includes the browser, GTK 2 and GTK 3 integration libraries, native plugin wrapper, and update checker. Paxage stages the shared and Linux resource manifests and produces the Opera Next Debian package. [Linux build graph](build-source-map.md#linux-build-graph)

The historical x64 package at `a478ba9525` is 16,211,516 bytes and contains 488 payload entries, including five x86-64 ELF files. Use it as a reference for what ships. For the port verdict, build both products with matching source inputs and toolchain versions on the same native host or runner. [Measured baseline](binary-parity.md) · [Historical x64 CI run](https://github.com/VOM7HC/presto/actions/runs/46232637163)

## CMake workspace

Provide `release` configure and build presets and a `stage` target. Keep the CMake definitions and scripts in `reunify/linux_x64/`. The Release workspace is `reunify/linux_x64/out/release/`.

| Directory | Contents |
| --- | --- |
| `source/` | Private snapshot of canonical product inputs, including Unix executable bits and symlinks |
| `build/` | Generated source inventory, PCH files, objects, and linked outputs |
| `stage/` | Staged Debian payload |
| `packages/` | Candidate `.deb` |
| `evidence/` | Exact commands, toolchain versions, logs, artifact inventories, and comparison results |

Have CMake own the product compile and link steps using the existing generation and packaging logic. Carry forward the Flower source filters, PCH selection, compile and link settings, and helper targets. Preserve the separation between the canonical tree and writable outputs. Put workflow YAML in `.github/workflows/` and cover changes to shared product inputs as well as the port. [Workspace conventions](reunify-plan.md#workspace-layout)

## Review gate

1. Build and stage both versions from clean workspaces. In a disposable CMake workspace, confirm that a manifest edit and a deleted generated file trigger the required rebuild in the same invocation. Confirm an unchanged build reuses valid outputs.
2. Compare the two Debian control records and payloads. Check architecture `amd64`, dependencies, relative paths, modes, links, ELF machine types, and relevant binary interfaces. Record per-file and package sizes and SHA-256 differences and explain material changes. [Parity procedure](binary-parity.md)
3. Launch each installed package through its `opera-next` wrapper in an isolated Linux environment with a display and a separate profile. Use the same loopback HTML page and require the JavaScript and layout assertion to pass. Record runtime evidence separately from packaging checks. [Packaged launch path](build-source-map.md#launch-from-the-staged-product)
4. Hand back the commit SHA, CI run, commands, verdicts, and evidence paths for review before starting another port.
