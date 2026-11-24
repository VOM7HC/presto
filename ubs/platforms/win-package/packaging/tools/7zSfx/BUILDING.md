# Building the Windows SFX modules

`7zsd_x64.sfx` and `7zsd_arm64.sfx` are built from 7-Zip 26.06 at commit
`d3296e39e1f1f92c7b41c0c3848e65640428d42d`. `7zSfxSetup-Opera.patch`
adds the `InstallPath="%%S"` and `GUIMode="2"` settings used by the
autoupdate package. `LICENSE.7zip.txt` contains the upstream license.

Clone the source, check out the pinned revision, and apply the patch:

```powershell
git clone https://github.com/ip7z/7zip.git C:\dev\7zip
git -C C:\dev\7zip checkout d3296e39e1f1f92c7b41c0c3848e65640428d42d
git -C C:\dev\7zip apply D:\Project\presto\ubs\platforms\win-package\packaging\tools\7zSfx\7zSfxSetup-Opera.patch
```

From a Visual Studio developer command prompt, build once per target:

```powershell
cd C:\dev\7zip\CPP\7zip\Bundles\SFXSetup
nmake /nologo /f makefile PLATFORM=x64 MY_SUB_SYS_VER=10.0 NO_ASM=1
nmake /nologo /f makefile PLATFORM=arm64 MY_SUB_SYS_VER=10.0 NO_ASM=1
```

The outputs are `x64\7zS.sfx` and `arm64\7zS.sfx`. Copy them here as
`7zsd_x64.sfx` and `7zsd_arm64.sfx`, respectively. The packager selects the
matching stub for both regular and autoupdate packages.
