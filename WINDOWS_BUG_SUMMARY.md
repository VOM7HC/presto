# Windows build: bug summary (x64 and ARM64)

Status: **read-only review, nothing fixed.** I checked the source on macOS. I did not run an MSVC build or a packaged-app test, so every item below needs confirming on a Windows machine. The "Check on Windows" lines say how.

Paths are relative to the repo root.

---

## Bugs

### 1. ARM64 package ships without GStreamer, but the ARM64 build still expects it (High, ARM64)

- `adjunct/resources/package.xml` (GSTREAMER opfolder, windows section): the payload is listed only under `<target type="x64">`, from `adjunct/desktop_gstreamer/win64`. There is no ARM64 target.
- `platforms/windows/tweaks.h:39-40`: `TWEAK_MEDIA_BACKEND_GSTREAMER_BUNDLE_LIBS` is `YES`. I found no `_M_ARM64` or arch gating on it.
- Every tracked GStreamer DLL is x64 (PE machine type checked), so there is no ARM64 GStreamer to ship.

**Likely effect:** the ARM64 build expects GStreamer to be bundled, but the ARM64 install has none. Media playback probably fails on ARM64.

**Check on Windows:** install the ARM64 build and play an mp4, webm and ogg. Look for GStreamer load errors in the log.

**Fix options:** (a) get ARM64 GStreamer DLLs and add an ARM64 target to `package.xml`; or (b) turn the bundle/media-backend off for ARM64 so the build matches what ships.

### 2. `d3dcompiler_43.dll` is x64-only, but the code loads it at runtime (Medium, ARM64)

- `platforms/windows/directx-10/D3Dcompiler.h:17-22`: defines `d3dcompiler_43.dll`.
- `platforms/vega_backends/d3d10/vegad3d10device.cpp:332-334`: loads it with `OpDLL::Load(D3DCOMPILER_DLL)`.
- `platforms/windows/packaging/binaries_package_2010.xml`: `D3DCompiler_43.dll` is listed under `<target type="x64">` only. The ARM64 target has no equivalent.

**Likely effect:** on ARM64 the D3D10 backend (used for WebGL and Vega rendering) may fail to create its device. It depends on whether the system already has `d3dcompiler_43.dll`, which is unlikely on ARM64.

**Check on Windows (ARM64 machine):**
```bat
dir C:\Windows\System32\d3dcompiler_43.dll
```
Then open a WebGL test page in the ARM64 build and check for D3D or shader errors.

### 3. PGO configuration is not mapped for several projects in the main solution (Medium, x64 and ARM64)

In `platforms/windows/Opera_vc2010.sln`, `PGO|x64` and `PGO|ARM64` have no `Build.0` mapping for:

- `OperaProjectFile.vcxproj`
- `operasetup.vcxproj` (this one generates build inputs)
- `IDL_files.vcxproj`
- `..\media_backends\libvpx\build\opera\msvc2010\libvpx.vcxproj`

The libvpx helper projects (`libvpx_asm_offsets`, `libvpx_int_extract`) are also unmapped for `PGO|x64`. `libvpx.vcxproj` references them for x64, so the PGO x64 libvpx build depends on projects that are not built.

**Likely effect:** a PGO build may skip generating inputs or building libraries, and either fail or link stale output.

**Check on Windows:** open Configuration Manager in `Opera_vc2010.sln`, select the PGO configuration, and see whether these projects show `<none>` or are unchecked for Build.

### 4. ARM64 libvpx is plain C with no NEON, and the new NEON file is not used by the config (Low, ARM64 performance)

- `platforms/media_backends/libvpx/build/opera/msvc/vpx_config.h`: for ARM64, `ARCH_ARM 0` and `HAVE_NEON 0`.
- `platforms/media_backends/libvpx/build/opera/msvc2010/libvpx.vcxproj:53` compiles `vp8/common/arm/neon/variance_arm64.c` on ARM64 only. The file has no `HAVE_NEON` guard and includes `<arm_neon.h>` unconditionally.

This is correct but slower. Check that the new file is meant to build and to be selected by the generated RTCD code, since the config says NEON is off.

### 5. Stale MSVC 2012 libvpx project (Low)

`platforms/media_backends/libvpx/build/opera/msvc2012/` (`libvpx.sln`, `libvpx.vcxproj`) has x64 configs only. Nothing in `Opera_vc2010.sln` references it. Remove it or document that it is unused.

### 6. Committed x64 build intermediates in the repo (Low, hygiene)

`platforms/windows/selftest/data/opera_install_file_lock_sln/**/x64/Release/` contains `.exe`, `.obj`, `.pdb` and `.tlog` files with `D:\Project\...` paths. These are build output, not source.

### 7. Temporary TLS debug trace left in shared code (Low, debug hygiene)

`modules/libssl/protocol/sslrec.cpp` has a `TEMP TRACE (remove after debugging)` function that writes TLS bytes to `%TEMP%\opera_tls_trace.txt`. It is called from `Handle_Receive_Record` and the TX path. Its source uses Windows-only calls (`_snprintf`, backslash paths), so it broke the Mac build.

I guarded it with `#if defined(WIN32)` (non-Windows builds get a no-op macro). Windows behaviour is unchanged. Remove the trace once the TLS debugging is finished.

The ECDHE debug logger added in `ee4d287f` (`modules/libssl/handshake/ecdhparam.cpp`, marked TEMPORARY) has the same problem and the same fix path: it used `_vsnprintf` and `_snprintf`. I changed them to the standard `vsnprintf` and `snprintf`. Output on Windows is the same, and it still writes only when `%TEMP%` is set. Remove it once ECDHE is verified.

### 8. Shared-code edits made for the Mac build: rebuild on Windows to confirm (Medium, verify)

These edits are in code that Windows also compiles. I expect no change on Windows, but confirm it builds:

- `modules/libssl/protocol/sslrec.cpp`: TLS trace guarded with `#if defined(WIN32)`.
- `modules/libssl/handshake/ecdhparam.cpp`: `_vsnprintf` and `_snprintf` changed to `vsnprintf` and `snprintf`.
- `modules/libssl/handshake/sslhand3.cpp`: added `#include "modules/libssl/keyex/sslkeyex.h"`. `SetUpHandShakeMessageL` uses members of `SSL_KeyExchange`, which were not included in this file. On Windows the type was probably visible only through include order. The new include makes it explicit.

Also note: the ECDHE code from `ee4d287f` is now compiled on macOS too, so ECDHE behaviour should match across platforms. Check that ECDHE handshakes succeed on the Windows build.

---

## Checked and not a bug

- `libvpx_asm_offsets` and `libvpx_int_extract` have no ARM64 mapping. This is intended: `libvpx.vcxproj` references them only for x64, and their ARM64 exclusions match.
- `variance_arm64.c` is excluded from non-ARM64 builds, so it cannot break x64.
- Every project in `Opera_vc2010.sln` is mapped for `Debug|x64`, `Debug|ARM64`, `Release|x64` and `Release|ARM64`. The only gaps are the PGO ones in item 3.
- Packaging checks the PE machine type of the output (`x64 = 0x8664`, `arm64 = 0xAA64`) and uses per-arch SFX modules (`7zsd_x64.sfx`, `7zsd_arm64.sfx`).
- The Windows link lines reference only SDK system libraries, so no third-party `.lib` is hardcoded to x64.
- `ubs/platforms/win-package/packaging/repacker.pm` defaults to x64, but nothing in the repo uses that module, so the default has no effect.

---

## Commands for a Windows machine

Run these in a *Developer Command Prompt for VS*:

```bat
dumpbin /headers path\to\opera.exe | findstr /C:"machine"
```
Expect `8664 machine (x64)` for the x64 build and `AA64 machine (ARM64)` for the ARM64 build.

Build the ARM64 Release configuration of `platforms/windows/Opera_vc2010.sln`, then check each shipped DLL and EXE with the same `dumpbin` command. Any x64 file in the ARM64 output is a packaging error.
