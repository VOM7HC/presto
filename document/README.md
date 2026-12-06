# Presto build documentation

| Document | Contents |
| --- | --- |
| [Current build workflows](current-build.md) | Six CI targets, platform build commands, and artifact checks |
| [Release build source map](build-source-map.md) | Shared generators, per-platform source selection, compiler and linker settings, and packaging code |
| [Two-stage reunify plan](reunify-plan.md) | Standalone ports, the shared union project, and the source and artifact layout |
| [Stage 2 union architecture](union.md) | Six native presets, artifact parity, and the proposed CMake-only CI cutover |
| [CMake migration verification](cmake-migration.md) | Build requirements, acceptance checks, and paired-build evidence |
| [Binary baseline and parity checks](binary-parity.md) | Measurements from all six uploaded artifacts and a procedure for comparing legacy and CMake outputs |
| [Windows x64 legacy build check](legacy-windows-x64.md) | Fresh local compile and link, packaging recovery, artifact comparison, and browser smoke results |
| [Linux x64 standalone port](linux-x64.md) | Legacy Flower build, CMake workspace, and Debian and runtime parity checks |
| [macOS x64 standalone port](macos-x64.md) | Intel Xcode build graph, app and DMG layout, and CMake parity checks |
| [macOS ARM64 standalone port](macos-arm64.md) | Apple silicon bundle and DMG parity |
| [Linux ARM64 standalone port](linux-arm64.md) | Native AArch64 build and Debian parity |
| [Windows ARM64 standalone port](win-arm64.md) | Native MSVC build and PE and COFF parity |

The reference baseline is [`a478ba9525`](https://github.com/VOM7HC/presto/commit/a478ba95257dfdc2120906fe2f3245fd56f2ba63). All six Release workflows passed on that commit. The source map follows the same commit. The reunify plan defines where the CMake candidates and their comparison evidence will live.
