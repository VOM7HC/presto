# Release build source map

This map follows the six Release CI paths at [`a478ba9525`](https://github.com/VOM7HC/presto/commit/a478ba95257dfdc2120906fe2f3245fd56f2ba63). Use the [workflow overview](current-build.md) for runner commands and artifact links. The source map starts at project generation and ends at the files uploaded by each job.

Use this map to preserve behavior when porting the build. For migration jobs, source-relative generators run inside a private snapshot under the target workspace in `reunify/`. [Workspace layout](reunify-plan.md#workspace-layout)

## Shared source generation

```mermaid
flowchart TD
    registry["adjunct, modules, and platforms readme.txt"] --> discovery["opera_module.py discovers modules"]
    discovery --> manifests["module.sources and generated module.sources_*"]
    config["Product config, features, and language inputs"] --> setup["operasetup.py"]
    setup --> emitted["Generated headers, protobuf sources, and strings"]
    emitted --> manifests
    manifests --> inventory["Plain and jumbo inventories, component and PCH groups"]
    inventory --> vs["Windows vcxproj_update.py"]
    inventory --> xcode["macOS buildproject.py"]
    inventory --> flower["Linux Flower scanSources"]
```

| Input | What consumes it and what comes out |
| --- | --- |
| `adjunct/readme.txt`, `modules/readme.txt`, and `platforms/readme.txt` | `ModuleSet.load` creates the module inventory. For a registered module with `module.sources`, `Module.getModuleSources` also reads `module.sources_*` from the generated directory. [Module discovery](../modules/hardcore/scripts/opera_module.py#L240) · [Inventory generation](../modules/hardcore/scripts/opera_module.py#L298) |
| Source annotations in `module.sources` | `ModuleSources` parses grouping and source options. It emits jumbo C++ translation units and plain and jumbo `sources.all` inventories. `SourcesSet` emits component membership and the `nopch`, `pch`, `pch_jumbo`, and `pch_system_includes` lists. [Manifest parser and emitters](../modules/hardcore/scripts/module_sources.py) |
| Product header, feature declarations, and code-generation inputs | `operasetup.py` schedules system, feature, tweak, API, component, message, DOM, CSS, preference, protobuf, locale, and other generators. `--generate_pch` requests the PCH headers from `pch_template.h` and sets the product-config include. `--only` lets the caller request individual steps. Windows and macOS call the broad driver. Flower schedules individual steps. [Driver and generator descriptions](../modules/hardcore/scripts/operasetup.py#L291) · [PCH generation](../modules/hardcore/scripts/opera_module.py#L430) |
| Protocol and desktop search definitions | The protobuf step writes C++ and headers before source-list generation so that new source names can enter the inventory. The separate desktop search generator writes `hardcoded_searches.inl`. [Protobuf adapter](../modules/hardcore/scripts/generate_protobuf.py) · [Generator order](../modules/hardcore/scripts/operasetup.py#L1361) · [Search generator](../adjunct/desktop_util/search/generate_hardcoded_searches.py) |
| Resource selection and packaging manifests | All three packages use `adjunct/resources/package.xml` with platform-specific selectors, directories, and binary inputs. `Shipping.pm` is shared by the platform packaging code. [Shared manifest](../adjunct/resources/package.xml) · [Manifest reader](../ubs/common/package/Shipping.pm) |

Standalone `sourcessetup.py` can return 2 when it changes files. Windows and macOS CI accept 0 and 2. Their explicit inventory pass uses `--ignore-missing-sources`, which turns off the source-existence check for that pass. The `operasetup.py` entry point maps a changed result to shell success. Preserve these result codes and declare the actual generated inputs and outputs in CMake. [Standalone source setup](../modules/hardcore/scripts/sourcessetup.py) · [Driver result handling](../modules/hardcore/scripts/operasetup.py#L1400)

## Windows build graph

```mermaid
flowchart TD
    python["Python setup, hardcoded searches, and source inventory"] --> projects["vcxproj_update.py creates projects and filters"]
    projects --> backend["Opera DLL, plugin wrapper, MAPI DLL"]
    sdk["Windows SDK MIDL and RC"] --> backend
    vpx["libvpx, with x64 assembly generation"] --> backend
    libs["TinyXML and static vcpkg libraries"] --> update["Update checker"]
    update --> backend
    launcher["desktop_starter project"] --> stage["BuildResources staging"]
    backend --> stage
    manifests["Windows binary and shared resource manifests"] --> stage
    stage --> release["Checkout-root Release tree"]
```

### MSBuild, compilation, and platform selection

| Code | Release job path |
| --- | --- |
| `operasetup.vcxproj`, `OperaProjectFile.vcxproj`, and CI setup | The CI Python commands run before MSBuild evaluates the solution. The solution also has setup and project-update projects. `Release` maps the project-update project to `Jumbo`. In the local reference build, MSBuild warned that the custom build commands did not produce `operasetup.dep` and `dummy.dep`. These are weak incremental-build dependencies. [Windows x64 workflow](../.github/workflows/windows-x64.yml#L62) · [Windows ARM64 workflow](../.github/workflows/windows-arm64.yml#L64) · [Solution](../platforms/windows/Opera_vc2010.sln#L145) |
| `vcxproj_update.py` and `*.vcxproj.template` | The generator uses the jumbo inventory by default. It filters OS modules and selects component memberships for the browser, plugin wrapper, and MAPI. It writes PCH metadata and per-module Release speed overrides from `optimize_speed.txt`. The generated projects and filters are build outputs. `desktop_starter` has its own project. [Project generator](../platforms/windows/vcxproj_update.py) · [Browser template](../platforms/windows/Opera.vcxproj.template) · [Speed overrides](../platforms/windows/optimize_speed.txt) |
| `Opera_vc2010.sln` and `Opera.vcxproj.template` | The VS 2026 toolset is `v145`. The browser DLL uses the static MSVC runtime, whole-program optimization, and Release PDB generation. The default browser optimization is `MinSpace`. The generator applies `MaxSpeed` to matching sources. The template links Windows system libraries and libvpx and compiles `opera.rc`. [Solution project dependencies](../platforms/windows/Opera_vc2010.sln#L6) · [Release project settings](../platforms/windows/Opera.vcxproj.template#L195) |
| `IDL_files.vcxproj` | The solution builds the IAccessible2 IDL dependencies before the browser DLL. MIDL writes headers, interface identifier sources, and proxy sources under `platforms/windows/IDL/`. That source-tree output is shared between builds in the same checkout. [MIDL settings](../platforms/windows/IDL_files.vcxproj#L37) |
| `libvpx.vcxproj`, `libvpx_asm_offsets.vcxproj`, and `libvpx_int_extract.vcxproj` | x64 Release builds the assembly offset and extractor projects and uses Yasm. ARM64 Release builds the libvpx library without building either x64 offset helper. Preserve the per-architecture source conditions in the legacy projects. [Solution Release mappings](../platforms/windows/Opera_vc2010.sln#L305) · [libvpx project](../platforms/media_backends/libvpx/build/opera/msvc2010/libvpx.vcxproj) |
| `autoupdate_checker_vc2010.vcxproj` | Links TinyXML, architecture-specific static cURL, OpenSSL, and zlib, plus the Windows libraries in the project. The `VcpkgInstalled` property defaults to `$(VcpkgRoot)/installed/$(VcpkgTriplet)`. The triplets are `x64-windows-static` and `arm64-windows-static`. [Dependency locations](../adjunct/autoupdate/autoupdate_checker/autoupdate_checker_vc2010.vcxproj#L81) · [Release link settings](../adjunct/autoupdate/autoupdate_checker/autoupdate_checker_vc2010.vcxproj#L184) |

### Staging

The solution runs `BuildResources` after the browser, starter, MAPI, and plugin-wrapper projects. It calls `buildresources.pl` with `SolutionDir`, `OutDir`, the configuration, the compiler path, and the MSBuild platform. The script derives checkout-root `Release/` and `VS_Output/temp`. Both architectures share these locations even though the compiled outputs start under `VS_Output/Release` or `VS_Output_ARM64/Release`. Use separate worktrees for a clean paired build. [Solution dependencies](../platforms/windows/Opera_vc2010.sln#L24) · [Resources project](../platforms/windows/BuildResources.vcxproj#L205) · [Path handling](../platforms/windows/packaging/scripts/buildresources.pl#L61)

`package_builder.pm` takes the architecture from the MSBuild platform, uses `windirs.xml` and `binaries_package_2010.xml` to route files, expands the shared resource manifest, and validates the staged PE architecture. The x64 manifest includes `D3DCompiler_43.dll` and the x64 shipping path includes GStreamer DLLs. Windows `zipFile` requires the `7z` command. The local build exposed a case where ZIP creation warned and MSBuild still returned success. Include the skin and dictionary archives in staging checks. The Release artifact is the unsigned staging tree. The same Perl module contains installer support for callers that supply package names. [Package builder](../ubs/platforms/win-package/packaging/package_builder.pm) · [Binary manifest](../platforms/windows/packaging/binaries_package_2010.xml) · [Directory mapping](../platforms/windows/packaging/windirs.xml) · [Staging options](../platforms/windows/packaging/scripts/buildresources.pl#L159) · [Local packaging check](legacy-windows-x64.md#packaging-failure-and-recovery)

## macOS build graph

| Code | Release job path |
| --- | --- |
| Both workflows and `prebuildscript.pl` | CI tries Xcode 16.1 and otherwise uses the selected Xcode. It installs Yasm and Perl `XML::Twig`, provides a Python alias, and builds a native thin target with signing disabled. The initial source setup and prebuild run before Xcode reads the project. Prebuild prepares default files and the framework header symlink, invokes the Mac product setup from the target build directory, generates hardcoded searches, and writes the project. [x64 workflow](../.github/workflows/macos-x64.yml) · [ARM64 workflow](../.github/workflows/macos-arm64.yml) · [Prebuild](../platforms/mac/scripts/prebuildscript.pl#L26) |
| `buildproject.py` and `project-skeleton.txt` | The generator filters modules and splits framework, plugin, and Mac app component membership. Both jobs pass `0` for jumbo and select the plain inventories. The generated source map is needed before project evaluation so emitted `g_message_*` files can enter the link. CI also writes the gitignored `Info.plist` and `version.plist` used by the app. [Source selection](../platforms/mac/scripts/buildproject.py#L365) · [Project skeleton](../platforms/mac/scripts/project-skeleton.txt) |
| `mainproject*.xcconfig`, `OperaFramework.xcconfig`, and `OperaApp.xcconfig` | CI runs the framework build before the app build. The shared configuration sets short `wchar_t`, disables C++ exceptions and RTTI, and uses the 10.13 x86_64 and 11.0 arm64 deployment settings. Release uses optimization level 3 and dead-code stripping. The framework has an export list and an executable-relative install path. The app and framework each have their own prefix header. Growl is weak-linked for Intel. [Shared config](../platforms/mac/xcodeconfigs/mainproject.xcconfig) · [Release config](../platforms/mac/xcodeconfigs/mainprojectRelease.xcconfig) · [Framework config](../platforms/mac/xcodeconfigs/OperaFramework.xcconfig) · [App config](../platforms/mac/xcodeconfigs/OperaApp.xcconfig) |
| libvpx Makefile | Xcode's legacy libvpx target passes the requested `ARCHS`. The Makefile runs per architecture with architecture and minimum-OS flags. Intel uses libvpx's Darwin x86_64 target. ARM64 uses the generic target. A multi-slice build combines the archives with `lipo -create`. [libvpx target](../platforms/mac/scripts/project-skeleton.txt#L282) · [Makefile](../platforms/media_backends/libvpx/build/opera/unix/Makefile#L29) |
| App phase and `buildresources.pl` | The app phase preprocesses the version plist, stages the shared manifest, adds encoding data, and thins copied Mach-O files for a single-architecture build. It stages the update bundle when available and includes Growl for x86_64. The standalone Windows/Linux update checker is absent from the Mac prebuild. [App phase](../platforms/mac/scripts/project-skeleton.txt#L489) · [Resource staging](../platforms/mac/scripts/buildresources.pl#L281) |

The jobs build `output/Release/Opera.app`, check the launcher slice with `lipo -archs`, then use `ditto` and `hdiutil` to package the app and an `/Applications` symlink into a UDZO DMG. Compare the framework install names, plist metadata, links, permissions, and slices inside the disk image as well as the compressed file size. The universal build documented in the root README is a separate check. [Package step](../.github/workflows/macos-x64.yml#L145) · [Universal build](../README.md#macos-x86_64-and-arm64-build-notes)

## Linux build graph

| Code | Release job path |
| --- | --- |
| `flower`, `main.py`, and `platforms/quix/module.build/product.flow.py` | The shell entry point selects Python 3 through `PYTHON`. The driver loads the module build configurations and flows. The default Quix desktop goal requests a package. Both CI jobs select Release and Debian packaging, and disable KDE4 and GStreamer. [Shell entry point](../flower) · [Driver](../platforms/flower/main.py#L95) · [Desktop goal](../platforms/quix/module.build/product.flow.py) |
| `hardcore.flow.py`, `00-hardcore.conf.py`, and `product.flow.py` | Flower schedules individual generators with `--only`, a generated source root, and per-step timestamp and dependency files. Source generation depends on protobuf generation and on selftests when enabled. The source-setup flow also requests product setup, which on Quix generates hardcoded searches. [Hardcore tasks](../platforms/flower/module.build/hardcore.flow.py) · [Generator arguments](../platforms/flower/module.build/00-hardcore.conf.py) · [Source setup](../platforms/flower/module.build/product.flow.py#L24) |
| `compile.flow.py` and GCC configuration | Release uses jumbo by default. The browser scans the PCH groups and removes other component groups while keeping framework sources. The native wrapper uses framework and plugin sources. Compile tasks consult the matching PCH and generated source tree, then use GCC `.d` dependencies. Link tasks write response files. The C++ mode is GNU++98 with `-fpermissive`, short `wchar_t`, no exceptions, and no RTTI. Default speed optimization is `-O3` with several passes disabled. Linux x64 adds `-m64`. AArch64 uses the compiler's native ABI. [Compile and link tasks](../platforms/flower/module.build/compile.flow.py) · [GCC flags](../platforms/flower/module.build/00-gcc.conf.py) · [Architecture override](../platforms/quix/module.build/gcc.conf.py) |
| `libvpx.flow.py` and the libvpx Makefile | The browser link requests `build/libvpx/libvpx.a`. Flower invokes the bundled Makefile with its output directory. Native x64 chooses `x86_64-linux-gcc`. Native AArch64 uses libvpx's generic GNU target. [Flower libvpx task](../platforms/quix/module.build/libvpx.flow.py) · [Makefile architecture selection](../platforms/media_backends/libvpx/build/opera/unix/Makefile#L23) |
| `platforms/paxage/module.build/flow.py` and `conf.py` | Packaging requests the browser, GTK 2 and GTK 3 libraries, native wrapper, update checker, translations, and encoding tables for the CI feature choices. It passes the shared resource and Paxage manifests, build root, package architecture, version, and feature-specific targets to the Perl `package` entry point. [Package tasks](../platforms/paxage/module.build/flow.py) · [Packager arguments](../platforms/paxage/module.build/conf.py#L48) · [Paxage manifest](../platforms/paxage/manifest.xml) |
| Debian handler and `global.inc` | The handler derives shared-library dependencies with `dpkg-shlibdeps` and calls `fakeroot dpkg-deb -Zxz -z9`. The packaging macros map x86_64 to `amd64` and AArch64 to `arm64`. The packaged browser is `usr/lib/opera-next/opera-next`. ARM64 CI checks both runner and package architecture. [Debian handler](../platforms/paxage/src/Handlers/Debian.pm) · [Package macros](../platforms/paxage/global.inc) · [ARM64 workflow](../.github/workflows/linux-arm64.yml) |

Flower's defaults separate generated sources under `build/src`, binaries under `build/bin`, and objects by binary. CMake needs equivalent source and package paths until it can replace these handoffs without changing the shipped layout. [Build-root defaults](../platforms/flower/default.py#L68) · [Binary paths](../platforms/flower/module.build/00-core.conf.py#L18)

## Launch from the staged product

| Platform | Startup path a parity smoke test should use |
| --- | --- |
| Windows | The staged `opera.exe` loads the adjacent `Opera.dll` and resolves `OpStart` and related named exports. Launch with `-pd <path>` for an isolated profile. [Launcher](../platforms/windows/desktop_starter/desktop_starter.cpp#L641) · [Profile option](../platforms/windows/pi/WindowsOpDesktopResources.cpp#L188) |
| macOS | Launch `Opera.app` as a bundle. The app component's `main` is in `QuickWidgetApp.cpp`. Its library handler finds the nested `Opera.framework` and resolves `WidgetInitLibrary`. The framework layout and links must survive packaging. [App entry point](../platforms/mac/QuickOperaApp/QuickWidgetApp.cpp#L23) · [Framework loader](../platforms/mac/QuickOperaApp/QuickWidgetLibHandler.cpp#L190) |
| Linux | Test the packaged `opera-next` wrapper in an isolated install. Paxage expands the wrapper with the package's resource and binary paths. `OPERA_PERSONALDIR` can select a separate test profile. The wrapper starts the executable whose `main` is in the Unix product. [Wrapper template](../platforms/paxage/scripts/opera) · [Unix entry point](../platforms/unix/product/main.cpp#L112) |

## Other legacy entry points

The workflows above cover the six Release artifacts. The repository also exposes these modes for local development and packaging. Keep their entry points available while Release parity is being established.

| Platform | Other modes and owning code |
| --- | --- |
| Windows | `Opera_vc2010.sln` maps x64 and ARM64 for Debug, Debug no selftests, Instrumented, PGO, and vTune. The browser template holds their distinct optimization, CRT, and PCH settings. `package_builder.pm` supports additional installer outputs when given package names. [Solution configurations](../platforms/windows/Opera_vc2010.sln#L67) · [Browser template](../platforms/windows/Opera.vcxproj.template) · [Packaging settings](../ubs/platforms/win-package/packaging/package_builder.pm#L41) |
| macOS | Xcode uses separate Debug and Release configs. The project skeleton contains prebuild, framework, app, libvpx, plugin-wrapper, and update targets. The root README explains the universal build with both slices. [Project skeleton](../platforms/mac/scripts/project-skeleton.txt#L267) · [Debug config](../platforms/mac/xcodeconfigs/mainprojectDebug.xcconfig) · [Universal build](../README.md#macos-x86_64-and-arm64-build-notes) |
| Linux | Flower exposes source setup, single-file compile, binary link, and run goals. The debug defaults enable development packaging under `run/`. Paxage also has RPM and tar handlers. The separate PGO flow builds and runs an instrumented binary before optimized linking. [Compile and link goals](../platforms/flower/module.build/compile.flow.py) · [Packaging choices](../platforms/paxage/module.build/conf.py) · [PGO flow](../platforms/quix/module.build/pgo.flow.py) |
