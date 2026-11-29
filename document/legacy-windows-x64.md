# Windows x64 legacy build check

The local Release build and the historical GitHub Actions artifact both use [`a478ba9525`](https://github.com/VOM7HC/presto/commit/a478ba95257dfdc2120906fe2f3245fd56f2ba63). The local build ran in a clean detached NTFS worktree. It ran the Windows CI Python steps in order and reused the installed `x64-windows-static` packages. [CI run and toolchain log](https://github.com/VOM7HC/presto/actions/runs/46232637176)

| Input | Local run |
| --- | --- |
| Build tools | Visual Studio 2026 v145, MSBuild 18.6.3.22110, MSVC 19.51.36244.0, Windows SDK 10.0.26100.0 |
| Generators and packager | Python 3.14.4, Strawberry Perl with XML::Twig 3.54, Yasm 1.3.0, and 7-Zip 26.06 for the staging retry |
| Static dependencies | cURL 8.23.0 with `ssl`, OpenSSL 3.6.5 port revision 2, and zlib 1.4. The CI log lists the same package versions. |
| Parallelism | Two MSBuild nodes and `CL_MPCount=2` on the local machine |
| Browser DLL source inventory | MSBuild's `Cl.items.tlog` lists 700 compile items. Of these, 123 have `_jumbo` in the source name. |

The four explicit Python steps and the clean MSBuild compile and link succeeded. The CI runner used Python 3.12.10 and Visual Studio Enterprise. The local run used Python 3.14.4 and Visual Studio Community, so the comparison below is a check against the historical package across two environments.

## Packaging failure and recovery

The first local build exited 0 with `locale/en/en.zip` and `skin/standard_skin.zip` missing. The Perl package builder calls `7z` by name to create these ZIPs. It reports a warning and returns a failure flag when the command fails, and `buildresources.pl` ignores that return value. The CI x64 existence check covers the launcher, browser DLL, and update checker, so the exit code and that check alone can miss both archives. [ZIP implementation](../ubs/platforms/win-package/packaging/package_builder.pm#L342) · [BuildResources caller](../platforms/windows/packaging/scripts/buildresources.pl#L182) · [CI artifact check](../.github/workflows/windows-x64.yml#L98)

The retry added the full 7-Zip CLI to the build process's `PATH` and reran the same solution target in the isolated worktree. MSBuild exited 0. Both ZIPs passed `7z t`. No source changes were needed. The two runs also warned about three missing declared outputs: `operasetup.dep`, `dummy.dep`, and `VS_Output/Release/defaults/dialog_dummy.ini`. Preserve the actual generated outputs and their ordering when defining CMake dependencies.

## Staged output comparison

| Check | Historical CI x64 | Local MSBuild x64 after retry |
| --- | ---: | ---: |
| Staged files | 327 | 327 |
| Staged file bytes | 54,802,108 | 54,999,228 |
| PE files with machine type `0x8664` | 18 | 18 |
| `Opera.dll` bytes | 20,824,064 | 20,988,416 |
| `opera.exe` bytes | 1,011,712 | 1,012,736 |
| `mapi/OperaMAPI.dll` bytes | 241,664 | 249,856 |
| `pluginwrapper/opera_plugin_wrapper.exe` bytes | 983,040 | 1,009,152 |
| `updatechecker/opera_autoupdate.exe` bytes | 6,050,816 | 6,048,256 |

The two trees have identical relative paths and matching SHA-256 hashes for 259 files. The remaining 68 files break down as follows.

- The 61 language files match after normalizing their `; Created on` lines. [Timestamp writer](../data/strings/scripts/makelang.pl#L790)
- The two ZIPs have the same byte counts, entry names, and extracted entry bytes. The archive SHA-256 hashes differ. The dictionary has 4 entries and the standard skin has 832.
- All five product PE files differ in size. Their direct DLL dependency sets match, and the named export and ordinal lists match for both DLLs. The browser DLL's PE code size is 15,495,680 bytes in CI and 15,610,368 locally. The comparison did not isolate which compiler or linker inputs account for the code-size difference.

## Same-machine repeat

A second clean NTFS worktree built Release x64 with 7-Zip on `PATH` from the start. Generation, compile, link, staging, and archive integrity checks passed in one run. Compared with the first local build after its staging retry, the repeat produced the same 700 browser compile items and all 327 staged paths at exactly the same per-file sizes. Both trees total 54,999,228 bytes.

SHA-256 matched for 259 of the 327 files. The files with different hashes were 61 language files, two ZIPs, and five PE files. All five PE files kept the same `.text` section sizes. The launcher and MAPI DLL also kept identical `.text` bytes, while the browser DLL, plugin wrapper, and update checker differed in that section. This is the measured repeatability of these two MSBuild runs on this host.

## Browser smoke test

The two local builds and the historical CI package launched from separate copies with isolated `-pd` profiles. The test initialized each profile with the current version and opened a local HTTP page in a new tab with hardware acceleration disabled. The page checked that Presto was present and that a CSS-sized element measured 123 pixels. JavaScript then set the window title to `Presto smoke PASS` and requested a proof URL on the loopback server. All three runs sent the proof request, showed the expected title, and exited with code 0.

Use `-newtab` for this test. An earlier attempt with `-nowin` started the browser but suppressed the command-line URL. The smoke check exercises startup, page loading, layout, and script execution on this Windows x64 host. [Personal-directory option](../platforms/windows/pi/WindowsOpDesktopResources.cpp#L188) · [URL handling](../adjunct/quick/application/OpBootManager.cpp#L489)

## Reproduce the legacy comparison

The paths in this report record the original local runs. For future CMake comparisons, collect copies of the reference artifacts and logs under the matching target’s `evidence/` directory. [Workspace layout](reunify-plan.md#workspace-layout)

1. Create a clean worktree at the reference commit. Use a short path on NTFS. If the main checkout already has Presto's post-checkout hook, disable hooks for worktree creation so the generator sequence is explicit.
2. Verify that `7z.exe`, Yasm, Perl with XML::Twig, and Python are on the process `PATH`. Verify that the static vcpkg triplet is installed or install it using the x64 CI command. [Dependency steps](../.github/workflows/windows-x64.yml#L35)
3. Run the four Python commands from the [Windows workflow overview](current-build.md#windows). Build with MSBuild Release x64, using the local `VcpkgRoot` and `-bl:<build-log-path>`.
4. Require all five product PE paths and both archives. Check all staged EXE and DLL machine types, run `7z t` on the ZIPs, and compare the full tree with the [binary comparison procedure](binary-parity.md).
5. Run the loopback page smoke test with a fresh profile initialized for the build version. For a later CMake comparison, use the same page and test settings on both stages.

The local evidence directory is `%TEMP%/presto-legacy-a478-x64`. It contains the MSBuild binary logs, `opera-dll-compile-units.txt`, `ci-vs-local-release.json`, `windows-x64-structure-diff.json`, and `runtime-smoke.json`. The repeat uses `%TEMP%/presto-legacy-a478-x64-repeat` and includes `local-release-repeat.json` with per-file and PE section results. The staged outputs are under `%USERPROFILE%/p-a478-x64/Release` and `%USERPROFILE%/p-a478-repeat/Release`. The other five legacy targets are covered by the [CI reference artifacts](current-build.md#release-ci-baseline).
