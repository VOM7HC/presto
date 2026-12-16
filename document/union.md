# Stage 2 union architecture

Build all six Release targets through one CMake entry point in `reunify/union/`. Keep the six standalone CMake projects and the original MSBuild, Xcode, and Flower paths runnable for comparison and rollback. Stage 2 starts after the Stage 1.5 CI checkpoint, using the standalone ports at `40c5ea04b3` as the build baseline.

## Entry point and ownership

Run both commands from `reunify/union/`. Use the same preset name for configuration and build. Each build preset runs the `stage` target.

```sh
cmake --preset <target>
cmake --build --preset <target>
```

| Presets | Native generator and compiler | Platform module owns |
| --- | --- | --- |
| `windows_x64`, `windows_arm64` | Visual Studio 2026 and MSVC | Jumbo and PCH groups, MIDL, RC, architecture-specific libvpx and vcpkg inputs, PE tools, and Release staging |
| `mac_x64`, `mac_arm64` | Xcode and Apple Clang | Plain source groups, Objective-C and Objective-C++, product Xcode project, per-target PCHs, frameworks, bundle resources, and DMG |
| `linux_x64`, `linux_arm64` | Ninja and native GCC | Flower source selection and flags, jumbo and PCH groups, libvpx recipes, helper targets, and Paxage Debian packaging |

The root `CMakeLists.txt` initializes the build and loads one platform module. `CMakePresets.json` chooses the native generator and architecture before compiler detection. Use one Windows module, one Mac module, and one Linux module, with the architecture-specific values declared where each platform uses them. Keep the Mac product subproject and its incremental configure/build boundary. Keep Windows RC support on both architectures and MASM support where used by x64. Retain the standalone ports' CMake version behavior during parity testing and record the actual CMake version alongside the compiler and SDK.

Union owns the preset names, workspace paths, common snapshot rules, and the `stage` contract. Each platform owns its generator commands, inventory format, CMake targets, and package steps. Share a helper when its behavior and inputs match across platforms. Build the product through union's own CMake graph. Preserve the standalone entry points so they can serve as independent references. [Release build source map](build-source-map.md)

```mermaid
flowchart TD
    preset["Six native Release presets"] --> root["Union CMake entry point"]
    product["Canonical Presto sources"] --> snapshot["Private per-target source snapshot"]
    root --> snapshot
    snapshot --> windows["Windows module and PE staging"]
    snapshot --> mac["Mac module, app assembly, and DMG"]
    snapshot --> linux["Linux module and Debian package"]
    windows --> evidence["Verified artifact and comparison evidence"]
    mac --> evidence
    linux --> evidence
```

## Workspaces and artifacts

Each preset owns `reunify/union/out/<target>/release/` with `source/`, `build/`, `stage/`, `packages/`, and `evidence/`. Keep the canonical tree read-only to build steps. Snapshot Unix modes and symlinks, and give source-relative generators their own writable snapshot. Separate build caches, generator outputs, and stages by target. Validate the real destination and its parent chain before recursive cleanup, including Windows junctions.

Windows delivers the staged Release tree. macOS delivers a thin app and DMG. Linux delivers the staged tree and Debian package. Compare and smoke-test an immutable candidate copy with a recorded SHA-256 or tree digest. Use a disposable workspace for edit tests. Check that the artifact selected for upload has the recorded digest. Keep versioned build definitions and scripts in `reunify/union/` and all generated outputs out of Git. [Workspace layout](reunify-plan.md#workspace-layout)

## Migration and parity gates

Bring in one platform pair at a time in this order.

1. Start the Windows x64 union port on the current Windows development machine.
2. Verify Windows ARM64 on its native runner.
3. Verify macOS x64 and ARM64 on their native runners.
4. Verify Linux x64 and ARM64 on their native runners.

Do all consolidation work from the current Windows PC. Use local Windows x64 standalone and union builds for the first feedback loop. Use the existing native CI runners for the other five targets and for the final Windows x64 sign-off. Verify both architectures of a platform before moving to the next pair.

- For each target, build standalone CMake and union CMake from matching product inputs on the same native runner and toolchain. Use isolated workspaces. Compare inventories, generated-source selection, and evaluated compile and link settings before comparing the shipped artifacts. Use the existing standalone-to-legacy evidence as the historical reference. Rebuild legacy in the same job when product inputs or toolchains change the baseline, or when a new difference needs diagnosis.
- Require clean staging and an unchanged rebuild that reuses valid outputs. In disposable workspaces, require a manifest edit and a deleted generated output to rebuild their consumers in the same invocation. Check that the canonical tree stays intact and two presets in one checkout keep their writes separate.
- Compare paths, metadata, architecture and binary interfaces using the platform guides. Require the appropriate PE and COFF, Mach-O and DMG, or ELF and Debian checks. Launch both CMake products with fresh profiles and compare the same loopback JavaScript and layout assertions. Verify the macOS universal package separately.
- Report size, hash, and material binary differences. Carry forward documented standalone-to-legacy differences. Treat a new union-to-standalone difference as open until explained and accepted. Save commands, tool versions, test results, and the uploaded candidate digest. [Binary comparison procedure](binary-parity.md)

| Target | Passing standalone CMake reference |
| --- | --- |
| Windows x64 | [`172215b8a2`](https://github.com/VOM7HC/presto/actions/runs/47617981301) |
| Windows ARM64 | [`40c5ea04b3`](https://github.com/VOM7HC/presto/actions/runs/47633238945) |
| macOS x64 | [`172215b8a2`](https://github.com/VOM7HC/presto/actions/runs/47617981287) |
| macOS ARM64 | [`1041dda6b0`](https://github.com/VOM7HC/presto/actions/runs/47624997469) |
| Linux x64 | [`172215b8a2`](https://github.com/VOM7HC/presto/actions/runs/47617981289) |
| Linux ARM64 | [`172215b8a2`](https://github.com/VOM7HC/presto/actions/runs/47617981297) |

The Windows ARM64 push run skipped the opt-in edit tests. Collect that result before signing off its Stage 1 incremental baseline. Record the deferred Windows cleanup issue in the union cleanup requirements. Linux package and interface checks passed with unexplained browser bytes. The macOS ARM64 framework matched in size and structure with differing bytes. Preserve those observations when interpreting the new comparisons.

## CI and manual verification

Every push to `master` runs `union-cmake.yml` with six independent native jobs. Each job builds its union preset, checks the product, runs the browser smoke test and uploads the verified deliverable and evidence. The six per-target CMake workflows and the six original legacy workflows run on manual dispatch.

Run a per-target CMake workflow to compare standalone and union on the same runner. The workflow archives the standalone workspace before building union from scratch at the same absolute path. This keeps embedded build paths comparable while isolating snapshots, caches and objects.

- Enable `fresh_legacy` to build the legacy reference as well. A structural failure or an unclassified binary difference in either comparison fails the job. Linux also checks Flower commands. macOS checks Xcode settings and compiler commands before archiving the standalone workspace. Missing response files fail verification. The ARM64 checker records the single permitted JPEG encoder flag separately. That exception applies only to the compile command. Binary differences still require classification.
- Enable `incremental` on macOS or Linux for an additional clean union build in a disposable clone of the selected commit. The checks cover an unchanged rebuild, a manifest edit, source changes and recovery of deleted generated files. The clone is discarded after testing. The original artifacts stay separate.

Inspect `review.json`, `commands.json`, the comparison reports and the optional `incremental/` logs in the evidence artifact. A failed comparison withholds the release output. Use the native runner for each architecture.
