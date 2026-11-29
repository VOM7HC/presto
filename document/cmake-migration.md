# CMake migration verification

Use the [two-stage reunify plan](reunify-plan.md) for the folder layout, port order, and branch checkpoints. Start with Windows x64 Release. The [legacy Windows x64 report](legacy-windows-x64.md) records a clean build, a same-machine repeat, and a passing browser smoke test.

## Build requirements

- Generate the source inventory before CMake evaluates the targets that consume it. Reconfigure when source manifests change. Declare generated headers and sources with their dependencies so deleted outputs are regenerated before compilation.
- Preserve each legacy target’s source filters, PCH groups, feature defines, optimization settings, and architecture-specific libraries. Keep Windows MIDL and RC steps, macOS bundle structure and framework settings, and Linux package inputs. [Release build source map](build-source-map.md)
- Give each preset its own writable source snapshot, build tree, and stage. Keep architecture-dependent writes inside that workspace. Use the same `stage` target contract for standalone and union.

## Acceptance checks

| Check | Expected result |
| --- | --- |
| Clean and incremental builds | A clean workspace stages successfully. An unchanged build reuses valid outputs. Editing a source manifest or deleting a generated file triggers the required regeneration. |
| Workspace isolation | Two presets can build in the same checkout with separate inputs and outputs. |
| Windows | The launcher, DLLs, helpers, skin ZIP, dictionary ZIP, and resources are present. Check PE machine types and ARM64 COFF headers and test both ZIPs. |
| macOS | Verify Mach-O slices, deployment targets, framework install names, bundle links, and contents inside the DMG. Verify universal packaging separately. |
| Linux | Check the Debian control record, payload paths, modes, links, and ELF machine types. |
| Browser behavior | Start each staged product with its own test profile. Load the same loopback page and require its JavaScript and layout check to pass. |

## Paired-build evidence

```mermaid
flowchart LR
    inputs["Matching product inputs and toolchain"] --> legacy["Legacy Release"]
    inputs --> solo["Standalone CMake Release"]
    legacy --> first["Stage 1 parity"]
    solo --> first
    first --> second["Stage 2 parity"]
    union["Union CMake Release"] --> second
```

Record the exact build commands, source revision, dependency and toolchain versions, file inventory, sizes, SHA-256 digests, and smoke results. Keep these records and copies of the comparison artifacts together under `evidence/` in the matching Release workspace. Investigate unexplained binary size changes against the measured legacy baseline. [Comparison procedure](binary-parity.md)

Preserve the legacy and standalone paths when adding union CI. Advance each checkpoint only after its required target checks pass.
