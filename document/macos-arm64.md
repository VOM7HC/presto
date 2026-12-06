# macOS ARM64 standalone CMake port

Port `reunify/mac_arm64/` on native Apple silicon with Apple Clang and the CMake Xcode generator. The legacy job uses `macos-15` and verifies the host is arm64. Record the actual Xcode and SDK selected by the runner. The ARM64 CMake build and paired runtime verification are pending. [Legacy workflow](../.github/workflows/macos-arm64.yml) · [Passing legacy run](https://github.com/VOM7HC/presto/actions/runs/47498976014)

## Architecture findings

- Run `sourcessetup.py --ignore-missing-sources` and accept exit codes 0 and 2, then run the Mac prebuild with `Release 0 arm64`. Generate the message sources before evaluating the target inventories. Keep the plain source groups and the app and framework prefix headers. The job supplies gitignored plist inputs and builds `OperaFramework` before `OperaApp` with `ARCHS=arm64 ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO`. [Mac source map](build-source-map.md#macos-build-graph)
- Preserve the ARM64 deployment target of macOS 11.0 and use libvpx's `generic-gnu` target with arm64 flags. Keep the framework export list and its install name `@executable_path/../Frameworks/Opera.framework/Versions/A/Opera`. The workflow's source plist contains a 10.13 placeholder, so compare the final plist separately from the Mach-O minimum OS. [Deployment settings](../platforms/mac/xcodeconfigs/mainproject.xcconfig) · [libvpx build](../platforms/media_backends/libvpx/build/opera/unix/Makefile)
- Preserve the launcher, framework, `PluginWrapper64.app`, `Update.app`, and 32 GStreamer libraries and plugins. Use Cocoa notifications and omit Growl and its registration ticket. Stage resources and thin copied Mach-O files before packing `Opera.app` and the `/Applications` link into a UDZO DMG. [Resource staging](../platforms/mac/scripts/buildresources.pl#L281) · [macOS x64 port guide](macos-x64.md)

The inspected historical artifact at `a478ba9525` was 19,055,180 bytes, with 312 regular bundle files, three bundle symlinks, and 36 thin ARM64 Mach-O images. The bundle count excludes the outer `Applications` link. Use a fresh paired ARM64 build for the review verdict. [Measured baseline](binary-parity.md)

## CMake workspace

Provide `release` configure and build presets and a `stage` target under `reunify/mac_arm64/`. CMake owns product compilation and linking. Reuse the legacy generation and packaging steps, with their writes confined to `out/release/`.

| Directory | Contents |
| --- | --- |
| `source/` | Private snapshot of canonical inputs, preserving applicable modes and symlinks |
| `build/` | Generated files, compiler outputs, and build intermediates |
| `stage/` | Runnable `Opera.app` |
| `packages/` | Verified `Opera-macos-arm64.dmg` |
| `evidence/` | Exact commands, toolchain and dependency versions, inventories, comparisons, and smoke results |

Keep generated outputs out of Git. Keep workflow YAML in `.github/workflows/` and follow the [Stage 1.5 CI policy](reunify-plan.md#stage-15-switch-automatic-product-ci-to-standalone-cmake). Run legacy and CMake Release on the same native runner with matching inputs. Check clean staging, an unchanged rebuild, and same-invocation regeneration after a source manifest edit or missing generated file. Run edit tests in a disposable workspace and verify the canonical sources remain intact. [Workspace layout](reunify-plan.md#workspace-layout)

## Parity checks

1. Mount both DMGs read-only. Compare paths, modes, symlinks, effective plists, and framework layout. Require the expected thin arm64 slice in every Mach-O image. Compare minimum OS load commands, install names, dependencies, and exported symbols.
2. Launch both app bundles from the mounted payloads with distinct `-pd` profiles. Require the loopback JavaScript and layout assertions to pass. Compare sizes and hashes and explain material differences. Hash and upload the exact candidate DMG used for parity and smoke tests.
3. Return the commit SHA, native CI or local run evidence, build commands, comparisons, and runtime results. Treat the universal build as a separate check. [Parity procedure](binary-parity.md)
