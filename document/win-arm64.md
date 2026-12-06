# Windows ARM64 standalone CMake port

Port `reunify/windows_arm64/` with the Visual Studio 2026 generator and native ARM64 MSVC. Use the legacy `windows-11-vs2026-arm` runner and verify both OS and build process architectures. The ARM64 CMake build and paired runtime verification are pending. [Legacy workflow](../.github/workflows/windows-arm64.yml) · [Passing legacy run](https://github.com/VOM7HC/presto/actions/runs/47498976087)

## Architecture findings

- Use the legacy Release generator sequence and architecture-specific Visual Studio inventory. Preserve jumbo groups, per-file settings, MIDL and RC inputs, and the solution's `Platform=ARM64` and `WholeProgramOptimization=true` behavior. Capture evaluated commands and use ARM64 settings for generated interfaces, objects, and libraries. [Windows build graph](build-source-map.md#windows-build-graph) · [Legacy build command](../.github/workflows/windows-arm64.yml#L97)
- The update checker links TinyXML and cURL, OpenSSL, and zlib from vcpkg's `arm64-windows-static` triplet. Follow the ARM64 libvpx project membership, including its NEON variance and SAD sources. The legacy ARM64 Release solution skips the x64 libvpx offset helper builds. Preserve the ARM64 Win32-thread ECMAScript stack-switch path. [Legacy architecture notes](../README.md#windows-x64-and-arm64-build-notes) · [Solution mappings](../platforms/windows/Opera_vc2010.sln)
- Legacy staging takes binaries from `VS_Output_ARM64/Release`. Preserve the launcher, `Opera.dll`, MAPI DLL, plugin wrapper, update checker, and resource layout. The historical ARM64 stage excludes the x64 D3DCompiler and GStreamer DLL payloads. Put `7z.exe` on the packaging process's PATH and verify the skin and dictionary ZIPs. [Binary manifest](../platforms/windows/packaging/binaries_package_2010.xml) · [ZIP packaging finding](legacy-windows-x64.md#packaging-failure-and-recovery)

The inspected historical artifact at `a478ba9525` contained 314 files totaling 48,705,934 bytes. Five staged PE files had ARM64 machine type `0xAA64`. Use a fresh paired ARM64 build for the review verdict. [Measured baseline](binary-parity.md)

## CMake workspace

Provide `release` configure and build presets and a `stage` target under `reunify/windows_arm64/`. CMake owns product compilation and linking. Reuse the legacy generation and packaging steps, with their writes confined to `out/release/`.

| Directory | Contents |
| --- | --- |
| `source/` | Private snapshot of canonical inputs, preserving applicable modes and symlinks |
| `build/` | Generated files, compiler outputs, and build intermediates |
| `stage/` | Runnable Windows Release tree |
| `packages/` | Reserved for package outputs if the target adds them. CI currently uploads the staged tree. |
| `evidence/` | Exact commands, toolchain and dependency versions, inventories, comparisons, and smoke results |

Keep generated outputs out of Git. Keep workflow YAML in `.github/workflows/` and follow the [Stage 1.5 CI policy](reunify-plan.md#stage-15-switch-automatic-product-ci-to-standalone-cmake). Run legacy and CMake Release on the same native runner with matching inputs. Check clean staging, an unchanged rebuild, and same-invocation regeneration after a source manifest edit or missing generated file. Run edit tests in a disposable workspace and verify the canonical sources remain intact. [Workspace layout](reunify-plan.md#workspace-layout)

## Parity checks

1. Compare staged paths, required resources, PE imports and exports, file sizes, and hashes. Run `7z t` on both ZIPs. Check every staged EXE and DLL for PE machine type `0xAA64`, and inspect COFF members of the static libraries with native `dumpbin /headers`, following the legacy workflow's library coverage.
2. Launch both staged browsers on native Windows ARM64 with separate `-pd` profiles. Require the loopback JavaScript and layout assertions to pass.
3. Preserve the exact stage used in the comparison and smoke test for upload. Return the commit SHA, run evidence, build commands, comparison, and smoke results. [Parity procedure](binary-parity.md)
