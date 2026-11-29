# Current build workflows

The workflows below describe the legacy reference builds. The [reunify plan](reunify-plan.md) defines where the standalone and union builds will keep their inputs and outputs.

## Release CI baseline

| Target | Runner | Uploaded product | Successful run |
| --- | --- | --- | --- |
| Windows x64 | `windows-2025-vs2026` | `Release/` tree | [Build](https://github.com/VOM7HC/presto/actions/runs/46232637176) |
| Windows ARM64 | `windows-11-vs2026-arm` | `Release/` tree | [Build](https://github.com/VOM7HC/presto/actions/runs/46232637212) |
| macOS x64 | `macos-15-intel` | Release DMG | [Build](https://github.com/VOM7HC/presto/actions/runs/46232637199) |
| macOS ARM64 | `macos-15` | Release DMG | [Build](https://github.com/VOM7HC/presto/actions/runs/46232637264) |
| Linux x64 | `ubuntu-24.04` | Debian package | [Build](https://github.com/VOM7HC/presto/actions/runs/46232637163) |
| Linux ARM64 | `ubuntu-24.04-arm` | Debian package | [Build](https://github.com/VOM7HC/presto/actions/runs/46232637162) |

[Build source map](build-source-map.md) · [Binary baseline and parity procedure](binary-parity.md)

## Generated source files

| Code | Role |
| --- | --- |
| [`operasetup.py`](../modules/hardcore/scripts/operasetup.py) | Produces configuration-dependent files. The Windows command generates PCH headers and protobuf sources before project generation. |
| [`sourcessetup.py`](../modules/hardcore/scripts/sourcessetup.py) | Processes module source manifests and produces plain and jumbo source lists under `modules/hardcore/setup/` and jumbo translation units. CI accepts exit codes 0 and 2. |
| [`generate_hardcoded_searches.py`](../adjunct/desktop_util/search/generate_hardcoded_searches.py) | Produces `hardcoded_searches.inl`. Windows CI checks the output before it generates the project. |
| [`vcxproj_update.py`](../platforms/windows/vcxproj_update.py) | Reads the generated source lists, selects sources by configuration and component, and updates Visual Studio projects and filters. Source groups carry PCH and per-source settings. |

## Windows

Both jobs start with Python, MSVC, the Windows SDK, Perl with `XML::Twig`, and static vcpkg builds of `curl[ssl]`, OpenSSL, and zlib. The x64 job also installs Yasm for libvpx. Both staging paths require `7z.exe` on `PATH` for the standard skin and dictionary ZIPs. ARM64 uses native MSBuild and explicitly enables whole-program optimization. [x64 workflow](../.github/workflows/windows-x64.yml) · [ARM64 workflow](../.github/workflows/windows-arm64.yml)

```mermaid
flowchart TD
    tools["MSVC, Python, Perl, vcpkg"] --> setup["operasetup.py and hardcoded search generation"]
    setup --> sources["sourcessetup.py"]
    sources --> projects["vcxproj_update.py"]
    projects --> solution["MSBuild Opera_vc2010.sln in Release"]
    solution --> stage["Stage binaries and resources in Release"]
    stage --> verify["Check expected files, with extra PE and COFF checks on ARM64"]
    verify --> upload["Upload Release tree"]
```

From the repository root, the x64 workflow runs this sequence after dependency installation. The workflow checks each command's result and verifies the generated files before building.

```powershell
python modules/hardcore/scripts/operasetup.py -DMSWIN=1 -DFEATURE_SELFTEST=NO -DSYSTEM_64BIT=YES --platform_product_config=platforms/windows/config.h --makelang_db=data/strings/english.db --makelang_db=adjunct/quick/english_local.db --makelang_opt=-E --mainline_configuration=current -I. --generate_pch
python adjunct/desktop_util/search/generate_hardcoded_searches.py
python modules/hardcore/scripts/sourcessetup.py --ignore-missing-sources
python platforms/windows/vcxproj_update.py
MSBuild.exe platforms/windows/Opera_vc2010.sln -t:Build -p:Configuration=Release -p:Platform=x64 "-p:VcpkgRoot=$env:VCPKG_INSTALLATION_ROOT" -m
```

The solution includes the browser DLL, launcher, plugin wrapper, MAPI DLL, update checker, libvpx, and TinyXML. It also has generator projects for setup, resources, IDL, and project updates. `BuildResources.vcxproj` calls `buildresources.pl`. The staging inputs use `VS_Output` for x64 and `VS_Output_ARM64` for ARM64. [Solution](../platforms/windows/Opera_vc2010.sln) · [Resource project](../platforms/windows/BuildResources.vcxproj) · [Windows build notes](../README.md#windows-x64-and-arm64-build-notes)

The x64 workflow checks `Opera.dll`, `opera.exe`, and `updatechecker/opera_autoupdate.exe`. ARM64 also requires the MAPI DLL and plugin wrapper. It checks PE machine type `0xAA64` for the scanned executables and DLLs and checks COFF machine headers in the selected static-library directories. Both upload the staged directory. The [local Windows x64 build check](legacy-windows-x64.md) records a staging failure that the CI x64 file check would miss.

## macOS

```mermaid
flowchart TD
    tools["Xcode and build dependencies"] --> sources["sourcessetup.py and prebuildscript.pl"]
    sources --> inputs["Generated message sources and Opera.xcodeproj"]
    inputs --> framework["xcodebuild OperaFramework"]
    plist["CI-generated Info.plist files"] --> framework
    framework --> app["xcodebuild OperaApp"]
    app --> arch["Check executable slice with lipo"]
    arch --> dmg["Stage Opera.app and create DMG"]
    dmg --> upload["Upload DMG"]
```

The prebuild step runs before Xcode loads the project so it can list the generated message sources for the framework link. CI builds the framework and then the app with signing disabled. Each job checks its architecture slice before staging the DMG. The README also documents a separate universal build with both slices. [x64 workflow](../.github/workflows/macos-x64.yml) · [ARM64 workflow](../.github/workflows/macos-arm64.yml) · [macOS build notes](../README.md#macos-x86_64-and-arm64-build-notes)

## Linux

```mermaid
flowchart TD
    tools["Native GCC, Python 3, and Ubuntu dependencies"] --> flower["flower shell entry point"]
    flower --> main["platforms/flower/main.py"]
    main --> release["Build Release with KDE4 and GStreamer disabled"]
    release --> deb["Create Debian package"]
    deb --> architecture{"CI target is ARM64?"}
    architecture -->|Yes| arch["Verify Debian Architecture field"]
    arch --> upload["Upload Debian package"]
    architecture -->|No| upload
```

Both jobs set `PYTHON=python3` and run the same command on native runners. ARM64 also checks `uname -m` and the Debian package's `Architecture` field. [Entry point](../flower) · [Python driver](../platforms/flower/main.py) · [x64 workflow](../.github/workflows/linux-x64.yml) · [ARM64 workflow](../.github/workflows/linux-arm64.yml)

```sh
./flower -j "$(nproc)" --release --without-kde4 --without-gstreamer --package=deb
```

## Source and packaging handoffs

| Platform | Handoff | Owning code |
| --- | --- | --- |
| Windows | Generated source lists to compile items | `vcxproj_update.py` reads the plain and jumbo source buckets, applies component and module filters, and emits file settings for the solution. [Project generator](../platforms/windows/vcxproj_update.py) |
| Windows | Build outputs to staged product | The resource project calls `buildresources.pl`; the packaging directory contains the binary package and directory manifests. [Resource project](../platforms/windows/BuildResources.vcxproj) · [Packaging directory](../platforms/windows/packaging) |
| macOS | Shared generator to app and framework targets | `prebuildscript.pl` invokes `operasetup.py` with the Mac product configuration, then calls `buildproject.py` with the project skeleton. The skeleton defines framework dependencies such as libvpx and the app resource build phase. [Prebuild script](../platforms/mac/scripts/prebuildscript.pl) · [Project generator](../platforms/mac/scripts/buildproject.py) · [Skeleton](../platforms/mac/scripts/project-skeleton.txt) |
| Linux | Shared generator to compilation | Flower's hardcore flows invoke individual `operasetup.py` generation steps. The compile flows scan sources, build the matching PCH files, compile per-source tasks, and link binaries. [Hardcore flows](../platforms/flower/module.build/hardcore.flow.py) · [Compile flows](../platforms/flower/module.build/compile.flow.py) |
| Linux | Desktop goal to Debian package | The Quix desktop goal requests the package flow. Paxage configures package type and staging settings. [Desktop flow](../platforms/quix/module.build/product.flow.py) · [Paxage configuration](../platforms/paxage/module.build/conf.py) |

[Measured artifact baseline and comparison procedure](binary-parity.md)
