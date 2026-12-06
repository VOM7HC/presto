# Presto CMake migration in two stages

All migration build inputs and outputs are inspectable under `D:\Projects\presto\reunify`. The existing Presto source tree remains canonical. Each build copies the product inputs it uses into a private source snapshot. Track CMake definitions and migration scripts in Git. Ignore source snapshots, generated files, binaries, packages, logs, and other build outputs. GitHub Actions YAML stays in `.github/workflows` and invokes the scripts under `reunify/`.

## Workspace layout

| Build | Release workspace |
| --- | --- |
| Stage 1 standalone | `reunify/<target>/out/release/` |
| Stage 2 union | `reunify/union/out/<target>/release/` |

Each Release workspace has the same layout.

| Directory | Contents |
| --- | --- |
| `source/` | Build-time snapshot of product sources, resources, and reused scripts. Legacy generators that require source-relative writes use this private tree. |
| `build/` | CMake cache, generated files with configurable output paths, objects, and linked build outputs |
| `stage/` | Staged candidate product and runtime resources |
| `packages/` | Candidate DMG or Debian package where the target produces one |
| `evidence/` | Build and smoke logs, file inventories, binary comparisons, and copies of the reference artifacts used for comparison |

Build definitions and port scripts live alongside `out/`. The legacy CI jobs retain their current working directories. Any reference artifacts and logs collected by migration jobs are gathered in the matching workspace under `evidence/`. Local commands and CI use the same presets and `stage` target.

## Stage 1 — Verify the standalone ports

| Order | Target folder | Build toolchain | Deliverable |
| --- | --- | --- | --- |
| 1 | `windows_x64` | Visual Studio 2026 and MSVC | Staged Release tree |
| 2 | `windows_arm64` | Visual Studio 2026 and native ARM64 MSVC | Staged Release tree |
| 3 | `mac_x64` | Xcode and Apple Clang | `Opera.app` and DMG |
| 4 | `mac_arm64` | Xcode and Apple Clang | `Opera.app` and DMG |
| 5 | `linux_x64` | Ninja and native GCC | Debian package |
| 6 | `linux_arm64` | Ninja and native GCC | Debian package |

Each target owns a standalone CMake project with a `release` configure and build preset. CMake owns product compilation and linking. Reuse the existing generators and packaging scripts and preserve source selection, PCH groups, flags, dependencies, and package layout.

Build the legacy product and the port from matching product inputs on the same host or runner. Verify the staged output and browser behavior for each target. The six standalone ports at `40c5ea04b3` form the Stage 1 integration baseline. [Build and verification procedure](cmake-migration.md)

## Stage 1.5. Switch automatic product CI to standalone CMake

Every push to `master` triggers all six standalone CMake workflows, regardless of which files change. For other branches, use manual dispatch. All six keep their native runners and existing build, verification, and upload steps. The macOS parity jobs still read plist inputs from their legacy workflow files.

Run the six legacy-only workflows through manual dispatch. CMake parity jobs still build the legacy references they use. Keep branch protection and required-check settings unchanged during this checkpoint. If a legacy workflow supplies a required check, resolve that dependency before merging Stage 1.5.

## Stage 2 — Consolidate under union

Use one CMake entry point in `reunify/union/` with six configure and build presets named after the Stage 1 target folders. Share generation, source inventory, and product target definitions where their behavior matches. Keep toolchain, platform source selection, and packaging rules in platform modules. Preserve the legacy jumbo build on Windows and Linux and the plain source build on macOS.

Start with Windows x64 on the current Windows development machine. Verify Windows ARM64 next on its native runner, then verify the macOS pair and the Linux pair on their native runners.

Consolidate from the Windows PC and compare each union preset against its standalone build in the existing native CMake workflow. Use the recorded legacy comparisons as the baseline and rebuild legacy when the baseline or a new difference needs checking. Keep standalone CMake as the automatic product build until all six union presets pass parity. Then activate a seventh workflow as the automatic union-only build on `master`, with a native job for each of the six presets. Keep the six existing CMake workflows for standalone-versus-union comparisons and keep the legacy workflows manually dispatchable. Push the Stage 2 checkpoint after all six presets pass. Verify the macOS universal build separately. [Stage 2 architecture and CI cutover](union.md) · [Binary and package checks](binary-parity.md)

```mermaid
flowchart LR
    product["Canonical Presto sources"] --> solo["Stage 1: six standalone CMake projects"]
    product --> legacy["Legacy MSBuild, Xcode, and Flower"]
    legacy --> pair["Verify each standalone build against legacy"]
    solo --> pair
    pair --> checkpoint["Six-target Stage 1 checkpoint"]
    checkpoint --> ci["Stage 1.5: standalone CMake becomes automatic product CI"]
    ci --> union["Stage 2: one union project with six presets"]
    union --> verify["Compare union with standalone and legacy"]
```

The [Windows x64 legacy report](legacy-windows-x64.md) supplies the first comparison baseline.
