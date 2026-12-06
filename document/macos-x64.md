# macOS x64 standalone CMake port

The Stage 1 project belongs in `reunify/mac_x64/`. Use the native Intel `macos-15-intel` runner, Apple Clang, and the CMake Xcode generator. The existing Xcode workflow provides the legacy reference. Its run at `c9b11870e0` passed with Xcode 16.1 and Apple Clang 16. The CMake port and runtime comparison are pending. [Legacy workflow](../.github/workflows/macos-x64.yml) · [Passing reference run](https://github.com/VOM7HC/presto/actions/runs/46448677129)

## Legacy architecture

```mermaid
flowchart TD
    manifests["Module manifests and Mac product configuration"] --> setup["Source setup and Mac prebuild"]
    setup --> inventory["Generated sources and plain target inventories"]
    inventory --> framework["OperaFramework"]
    inventory --> launcher["OperaApp"]
    inventory --> plugin["PluginWrapper64"]
    vpx["Intel libvpx archive"] --> framework
    framework --> bundle["Assemble Opera.app and stage resources"]
    launcher --> bundle
    plugin --> bundle
    update["Update.app target and resource-stage executable copy"] --> bundle
    bundle --> dmg["UDZO DMG with Applications link"]
```

| Area | Finding and port requirement |
| --- | --- |
| Generation order | CI runs `sourcessetup.py --ignore-missing-sources`, accepting exit codes 0 and 2. It then runs `prebuildscript.pl` with `Release 0 x86_64` before Xcode opens the project. The prebuild runs the Mac product setup, generates hardcoded searches and framework headers, and calls `buildproject.py`. Generated message sources must exist before the target inventory is evaluated. [Prebuild](../platforms/mac/scripts/prebuildscript.pl#L26) · [Project generation](../platforms/mac/scripts/buildproject.py#L365) |
| Source ownership | The `0` selects plain source inventories. Keep Mac-specific source filters, per-target component membership, per-file language and flags, and separate app and framework prefix headers. Capture evaluated Xcode settings and compile and link commands for the reference. [Target source selection](../platforms/mac/scripts/buildproject.py#L388) · [App settings](../platforms/mac/xcodeconfigs/OperaApp.xcconfig) · [Framework settings](../platforms/mac/xcodeconfigs/OperaFramework.xcconfig) |
| Intel build | CI sets `ARCHS=x86_64 ONLY_ACTIVE_ARCH=YES` and disables signing. Keep the macOS 10.13 deployment target, shared Release settings, and libvpx's `x86_64-darwin12-gcc` target with Yasm. Preserve the framework export list, weak linkage, including Intel Growl, and the executable-relative framework install name. [Shared settings](../platforms/mac/xcodeconfigs/mainproject.xcconfig) · [Release settings](../platforms/mac/xcodeconfigs/mainprojectRelease.xcconfig) · [libvpx Makefile](../platforms/media_backends/libvpx/build/opera/unix/Makefile#L29) |
| Bundle assembly | `OperaApp` is the launcher. It loads the nested `Opera.framework`. The framework, plugin wrapper, and update app have distinct Xcode targets. CI creates gitignored `Info.plist` and `version.plist` inputs. Preserve the app's plist preprocessing, Rez and resource phases, and the framework strip step where applicable. [Target graph](../platforms/mac/scripts/project-skeleton.txt#L298) · [Build phases](../platforms/mac/scripts/project-skeleton.txt#L440) |
| Resource staging | `buildresources.pl` uses the shared resource manifest and Mac directory mapping. It stages encoding data and third-party GStreamer binaries, thins copied Mach-O files, stages the Intel Growl framework and registration ticket, and copies the launcher into the update app during staging. Compare the **final** helper bundles after all build phases. [Resource staging](../platforms/mac/scripts/buildresources.pl#L281) |
| Disk image | CI packages `output/Release/Opera.app` with `ditto` and `hdiutil create -format UDZO`. The disk image has an `Applications` symlink pointing to `/Applications`. The CI architecture check covers the launcher. Inspect the whole mounted bundle for the migration review. [Disk image step](../.github/workflows/macos-x64.yml#L145) |

The legacy workflow builds `OperaFramework` and then `OperaApp` with separate `xcodebuild` calls. Run the workflow's source setup and plist steps first. From `platforms/mac/`, use the same Release settings for both targets.

```sh
for target in OperaFramework OperaApp; do
  xcodebuild -project Opera.xcodeproj -target "$target" -configuration Release \
    ARCHS=x86_64 ONLY_ACTIVE_ARCH=YES CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO build || exit
done
```

## Measured reference

I inspected the DMG uploaded by the legacy run at `c9b11870e0`. It is **20,605,605 bytes** and contains 319 regular bundle files and seven bundle symlinks. All **37 Mach-O images** are thin x86_64. They include the 69,472-byte launcher, the 22,988,704-byte Opera framework binary, the plugin wrapper, updater, Growl, and 32 GStreamer libraries and plugins. The earlier baseline records the launcher and framework deployment target and framework install name. Artifact inspection was performed on Windows. The paired launch test requires macOS. [Earlier binary baseline](binary-parity.md) · [Inspected artifact run](https://github.com/VOM7HC/presto/actions/runs/46448677129)

## CMake workspace

Provide `release` configure and build presets and a `stage` target. Keep definitions and scripts in `reunify/mac_x64/`. Keep generated data in `reunify/mac_x64/out/release/`.

| Directory | Contents |
| --- | --- |
| `source/` | Private product snapshot with Unix modes and symlinks. Run source-relative generators here. |
| `build/` | Generated inventories, PCHs, objects, linked outputs, and bundle assembly intermediates |
| `stage/` | Runnable `Opera.app` |
| `packages/` | `Opera-macos-x64.dmg` |
| `evidence/` | Commands, toolchain versions, build logs, bundle inventories, binary comparisons, and smoke results |

CMake owns product compilation and linking. Reuse the existing generator and resource-packaging steps within the private workspace. Keep workflow YAML in `.github/workflows/` and follow the [Stage 1.5 CI policy](reunify-plan.md#stage-15-switch-automatic-product-ci-to-standalone-cmake). Verify that canonical sources keep their content, modes, and link targets. [Workspace conventions](reunify-plan.md#workspace-layout)

## Review gate

1. Build legacy and CMake Release on the same Intel runner with matching inputs and toolchain versions. Verify a clean build, an unchanged rebuild, and same-invocation regeneration after a manifest edit or deletion of a generated source. Use a disposable workspace for edit tests.
2. Mount both DMGs read-only and compare the complete payload. Check bundle paths, plist values, file modes, symlink targets, and the `Applications` link. Check every Mach-O image with `lipo` and compare relevant load commands, minimum OS versions, install names, and exports. Record size and SHA-256 differences and explain material changes. [Parity procedure](binary-parity.md)
3. Launch both staged app bundles on native macOS with separate profiles and the same loopback page. Require JavaScript and layout proof. The Mac launcher supports `-pd` with a separate personal directory. [Profile handling](../platforms/mac/File/FileUtils_Mac.cpp#L373)
4. Record the SHA-256 of the exact DMG used for comparison and smoke testing and upload that same file. Keep edit-test packages separate. Return the commit SHA, CI run, commands, verdicts, and evidence paths for review. The ARM64 and universal builds have separate checks.
