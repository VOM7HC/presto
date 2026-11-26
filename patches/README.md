# OpenOpera Patches
A collection of patches for the Opera 12.15 source code, feel free to make a pull request if you have anything to add or fix.

The source tree is described in the [root README](../README.md). Build steps are in [Build](../README.md#build).

If you have any issues with Opera 12.15 please make a report on the [openopera-issues project](https://github.com/PrestoXen/openopera-issues/issues), or if you have problems with a patch please visit [the issue tracker here](https://github.com/PrestoXen/openopera-patches/issues).

You're also welcome to join the OpenOpera IRC: http://site.anonnet.org/webirc/openopera  
Or join #openopera on crowley.anonnet.org:6697

## Status for this tree

This tree builds x86-64 Linux, Windows x64 and ARM64, and macOS x86_64 and arm64. It has no 32-bit or ARM32 targets. The status below was checked against the current working tree with `git apply --check`.

| File | Status |
|---|---|
| [FalseNullFix.patch](FalseNullFix.patch) | does not apply cleanly |
| [Delete_[]_non-array_type.patch](Delete_%5B%5D_non-array_type.patch) | applies cleanly |
| [DisableClickToActivate.patch](DisableClickToActivate.patch) | applies cleanly |
| [LoadImagesParser.patch](LoadImagesParser.patch) | applies cleanly |
| [VP9Fix.patch](VP9Fix.patch) | applies cleanly |
| [LinuxBuildFix.patch](LinuxBuildFix.patch) | already applied |
| [LinuxReleaseFix.patch](LinuxReleaseFix.patch) | does not apply cleanly; `platforms/flower/module.build/00-gcc.conf.py` has changed |
| [JSExecutionFix.patch](JSExecutionFix.patch) | does not apply cleanly; `platforms/flower/module.build/00-gcc.conf.py` has changed |
| [FixFreeType.patch](FixFreeType.patch) | already applied |
| [PiFixes.patch](PiFixes.patch) | already applied |
| [ArmFixes.patch](ArmFixes.patch) | obsolete; 32-bit ARM support was removed |
| [PiInstructions.txt](PiInstructions.txt) | obsolete; 32-bit ARM (Raspberry Pi) builds were removed |
| [VS2015Fix.patch](VS2015Fix.patch) | does not apply cleanly |

## Contents

### General patches
- [FalseNullFix.patch](FalseNullFix.patch): patch to fix some FALSE->NULL errors
- [Delete_[]_non-array_type.patch](Delete_%5B%5D_non-array_type.patch): patch to fix a crash that is occurring when viewing some websites
- [VP9Fix.patch](VP9Fix.patch): VP9 support patch (requires libvpx-1.3.0 (exactly)), no Windows support atm
- [DisableClickToActivate.patch](DisableClickToActivate.patch): disables "Click to activate" on Flash applets
- [LoadImagesParser.patch](LoadImagesParser.patch): TWEAK_LOGDOC_LOAD_IMAGES_FROM_PARSER turned into two preferences

### Linux patches
- [LinuxBuildFix.patch](LinuxBuildFix.patch): fixes some build issues on Linux
- [LinuxReleaseFix.patch](LinuxReleaseFix.patch): makes Linux release builds more stable
- [JSExecutionFix.patch](JSExecutionFix.patch): patch to fix javascript execution errors when building with modern compilers (g++ 5.x+)
- [PiInstructions.txt](PiInstructions.txt): instructions on building for Raspberry Pi
- [PiFixes.patch](PiFixes.patch): patches for building on Raspberry Pi
- [ArmFixes.patch](ArmFixes.patch): patches for building for ARM platform (needed for Pi)
- [FixFreeType.patch](FixFreeType.patch): fix building against the system version of libfreetype with newer versions of the FreeType API

### Windows patches
- [VSInstructions.md](VSInstructions.md): guide for building with VS2010 and VS2015 (you should also read the alt version below). Some steps describe 32-bit builds, which are no longer supported.
- [VSInstructionsAlt.txt](VSInstructionsAlt.txt): translated instructions provided by RedCatX, [source](https://geektimes.ru/post/284588/)
- [VS2015Fix.patch](VS2015Fix.patch): patch for building on VS2015

### Gstreamer (Opera patched edition)
- [GST-Opera_instructions.txt](GST-Opera_instructions.txt): guide for cloning the broken gst-opera repo into a working state
- [GST-Opera_clone.bat](GST-Opera_clone.bat): batch script to clone the broken gst-opera repo (requires wget & git for Windows)
- [GST-Opera_clone.sh](GST-Opera_clone.sh): shell script to clone the broken gst-opera repo (requires wget & git)
- [gst-opera_opensource.opera.com.zip](http://www22.zippyshare.com/v/Wp1PrPRW/file.html): all the gst-opera repos, already cloned and zipped, with small edits for VS2015 support (external download)
