# Binary baseline for CMake parity

The measurements below come from the six uploaded artifacts for [`a478ba9525`](https://github.com/VOM7HC/presto/commit/a478ba95257dfdc2120906fe2f3245fd56f2ba63). Workflow run links are in the [CI baseline table](current-build.md#release-ci-baseline). The Windows sizes are for the extracted `Release` trees. The macOS and Linux package sizes are for the compressed files.

| Artifact | x64 | ARM64 |
| --- | ---: | ---: |
| Windows Release tree files | 327 | 314 |
| Windows Release tree bytes | 54,802,108 | 48,705,934 |
| Windows `Opera.dll` bytes | 20,824,064 | 20,088,320 |
| Windows `opera.exe` bytes | 1,011,712 | 998,400 |
| Windows `updatechecker/opera_autoupdate.exe` bytes | 6,050,816 | 5,580,288 |
| Windows staged PE files checked | 18 | 5 |
| macOS DMG bytes | 20,645,033 | 19,055,180 |
| macOS app bundle regular files | 319 | 312 |
| macOS app bundle symlinks | 7 | 3 |
| macOS app bundle Mach-O images checked | 37 | 36 |
| macOS app launcher bytes | 69,472 | 90,936 |
| macOS Opera framework binary bytes | 22,988,704 | 21,216,856 |
| Linux Debian package bytes | 16,211,516 | 15,195,348 |
| Linux Debian payload entries | 488 | 488 |
| Linux `usr/lib/opera-next/opera-next` bytes | 38,454,232 | 36,696,352 |

The Windows audit checked the PE headers of every staged `.exe` and `.dll`. All 18 x64 files had machine type `0x8664`, and all five ARM64 files had type `0xAA64`. Compare each architecture against its own reference tree. The x64 artifact includes `D3DCompiler_43.dll` and GStreamer DLLs absent from the ARM64 tree. CI checks ARM64 static libraries in its build directories before upload.

The Linux audit read the Debian control metadata and inspected the ELF headers in both payloads. Each package has five ELF files, including the main executable, GTK 2 and GTK 3 libraries, update checker, and plugin wrapper. The x64 package reported `amd64` and ELF machine 62. The ARM64 package reported `arm64` and ELF machine 183. Both payloads have 341 regular files, 144 directories, and three symlinks with matching targets. The main executable has mode `0755` in both. Both control records identify `opera-next` version `12.15.9999` and carry the same `Depends` field.

The full 7-Zip CLI unpacked both DMGs and listed their APFS volumes on Windows. The audit extracted each regular file inside the app bundle. All 37 Mach-O images in the x64 bundle were thin x86_64, with CPU type `0x01000007`. All 36 in the ARM64 bundle were thin arm64, with CPU type `0x0100000C`. That includes the launcher, Opera framework, plugin wrapper, update app, and 32 GStreamer modules in each bundle. The extra x64 image is Growl. [7-Zip download](https://www.7-zip.org/download.html)

The launcher and framework Mach-O load commands declare macOS 10.13.0 for x64 and 11.0.0 for ARM64. Both framework binaries use the install name `@executable_path/../Frameworks/Opera.framework/Versions/A/Opera`. The outer disk image also has an `/Applications` link.

## Capture a comparable reference

For each migration target, collect the reference artifacts, inventories, and comparison logs in that target workspace’s `evidence/` directory. Stage 1 compares standalone with legacy. Stage 2 compares union with both. [Workspace layout](reunify-plan.md#workspace-layout)

Record the Git SHA, compiler and SDK versions, dependency versions, Release flags, and package settings for both builds. For the first Windows comparison, build the legacy and CMake outputs in separate clean worktrees on the same machine or runner image. Capture Windows compiler and linker command lines with an MSBuild binary log (`/bl`). Save an artifact inventory with relative path, file type, size in bytes, SHA-256, and binary machine type. Include link targets and executable permissions on macOS and Linux.

| Inspect | Windows | macOS | Linux |
| --- | --- | --- | --- |
| Staged content | Relative paths and SHA-256 | Mounted DMG and app tree, including symlinks | `dpkg-deb --contents` and extracted payload |
| Architecture and dependencies | `dumpbin /headers`, `/dependents`, `/imports`, and `/exports` | `lipo -archs`, `otool -L`, and Mach-O load commands | `readelf -h -d -Ws` |
| Size changes | PE section sizes and staged-file deltas | Mach-O slice sizes and DMG size | ELF section sizes, payload sizes, and Debian package size |

For the migration, require parity in deliverable paths, target architecture, required resources, binary interfaces, and launch behavior. Track size per file and per package. Investigate any unexplained change, especially in the browser binary, instead of allowing an arbitrary percentage. Exact byte size is a useful diagnostic, but two different files can have the same size. SHA-256 equality proves exact bytes. Establish what the legacy build reproduces across two clean runs before making exact hashes or byte counts mandatory. In the two local legacy Windows x64 builds, every staged file had the same size and 259 of 327 had the same hash. Three product binaries also differed inside their equal-sized code sections. Use that measured baseline when classifying CMake differences. [Same-machine repeat](legacy-windows-x64.md#same-machine-repeat)

Run the staged browser with a fresh profile and a local HTML page for the first smoke check. The measurements above establish artifact structure and architecture. The [local Windows x64 build check](legacy-windows-x64.md#browser-smoke-test) records a separate launch test and a comparison with the historical CI x64 artifact.
