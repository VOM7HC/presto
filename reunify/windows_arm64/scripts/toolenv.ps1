# Shared tool discovery for the Windows ARM64 legacy and CMake builds.
# Dot-source this file; it defines functions. Works in Windows PowerShell
# 5.1 (native ARM64 on Windows 11 ARM64) and in PowerShell 7.

# The helper scripts import each other; keep Python from writing __pycache__
# into checkouts that are fingerprinted.
$env:PYTHONDONTWRITEBYTECODE = '1'

$script:PrestoTriplet = 'arm64-windows-static'

function Find-PrestoVsInstall {
  $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
  $path = & $vswhere -latest -version '[18.0,19.0)' -requires Microsoft.Component.MSBuild Microsoft.VisualStudio.Component.VC.Tools.ARM64 -property installationPath
  if (-not $path) { throw 'Visual Studio 2026 with MSBuild and the ARM64 MSVC tools was not found' }
  return $path
}

# The native ARM64 MSBuild, as the legacy windows-arm64.yml job uses it.
function Find-PrestoMSBuild {
  $exe = Join-Path (Find-PrestoVsInstall) 'MSBuild\Current\Bin\arm64\MSBuild.exe'
  if (-not (Test-Path $exe)) { throw "native ARM64 MSBuild.exe not found at $exe" }
  return $exe
}

function Find-PrestoMsvcBin {
  $vs = Find-PrestoVsInstall
  $vcver = (Get-Content (Join-Path $vs 'VC\Auxiliary\Build\Microsoft.VCToolsVersion.default.txt')).Trim()
  $bin = Join-Path $vs "VC\Tools\MSVC\$vcver\bin\Hostarm64\arm64"
  if (-not (Test-Path (Join-Path $bin 'cl.exe'))) { throw "native ARM64-hosted ARM64 cl.exe not found in $bin" }
  return $bin
}

function Find-PrestoDumpbin { return (Join-Path (Find-PrestoMsvcBin) 'dumpbin.exe') }

# CMake 4.2 or newer: an explicit path (build.ps1 -CMake or PRESTO_CMAKE), the
# Visual Studio copy, then PATH.
function Find-PrestoCMake([string] $Preferred = '') {
  $candidates = @()
  if ($Preferred) { $candidates += $Preferred }
  $candidates += (Join-Path (Find-PrestoVsInstall) 'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe')
  $candidates += 'C:\Program Files\CMake\bin\cmake.exe'
  $candidates += @(Get-Command cmake.exe -All -ErrorAction SilentlyContinue | ForEach-Object Source)
  foreach ($c in $candidates) {
    if (-not $c -or -not (Test-Path $c)) { continue }
    $v = ((& $c --version) | Select-Object -First 1)
    if ($v -match 'cmake version (\d+)\.(\d+)' -and ([int]$Matches[1] -gt 4 -or ([int]$Matches[1] -eq 4 -and [int]$Matches[2] -ge 2))) { return $c }
  }
  throw 'CMake 4.2 or newer is required for the Visual Studio 18 2026 generator'
}

# PE machine type of an executable (0xAA64 = ARM64, 0x8664 = x64).
function Get-PrestoPeMachine([string] $Path) {
  $stream = [IO.File]::OpenRead($Path)
  $reader = New-Object IO.BinaryReader($stream)
  try {
    if ($reader.ReadUInt16() -ne 0x5A4D) { throw "missing MZ header: $Path" }
    $stream.Position = 0x3C
    $stream.Position = $reader.ReadInt32()
    if ($reader.ReadUInt32() -ne 0x00004550) { throw "missing PE signature: $Path" }
    return ('0x{0:X4}' -f $reader.ReadUInt16())
  }
  finally { $reader.Dispose(); $stream.Dispose() }
}

# The OS and this process must be native ARM64 (legacy job: "verify native
# ARM64 runner"). Returns the architecture record for the evidence.
function Assert-PrestoNativeArm64 {
  $os = [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
  $proc = [System.Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture.ToString()
  if ($os -ne 'Arm64' -or $proc -ne 'Arm64') {
    throw "expected a native Windows ARM64 host; OS=$os process=$proc"
  }
  return [ordered]@{ os_architecture = $os; process_architecture = $proc; processor_architecture = $env:PROCESSOR_ARCHITECTURE
    processor = ((Get-CimInstance Win32_Processor | Select-Object -First 1).Name) }
}

# Machine types of the build processes the legacy and CMake builds start.
function Get-PrestoBuildProcessArchitectures([string] $CMake = '') {
  $bin = Find-PrestoMsvcBin
  $tools = [ordered]@{
    powershell = (Get-Process -Id $PID).Path
    msbuild = Find-PrestoMSBuild
    cl = Join-Path $bin 'cl.exe'
    link = Join-Path $bin 'link.exe'
    lib = Join-Path $bin 'lib.exe'
    dumpbin = Join-Path $bin 'dumpbin.exe'
    python = ((& python -c 'import sys; print(sys.executable)') -join '').Trim()
    sevenzip = (Get-Command 7z.exe -ErrorAction SilentlyContinue | ForEach-Object Source)
    perl = (Get-Command perl.exe -ErrorAction SilentlyContinue | ForEach-Object Source)
  }
  if ($CMake) { $tools.cmake = $CMake }
  $midl = Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin\*\arm64\midl.exe' -ErrorAction SilentlyContinue | Sort-Object FullName | Select-Object -Last 1
  if ($midl) { $tools.midl = $midl.FullName }
  $rc = Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\bin\*\arm64\rc.exe' -ErrorAction SilentlyContinue | Sort-Object FullName | Select-Object -Last 1
  if ($rc) { $tools.rc = $rc.FullName }
  $out = [ordered]@{}
  foreach ($k in $tools.Keys) {
    $p = $tools[$k]
    $m = $null
    if ($p -and (Test-Path $p)) {
      try { $m = Get-PrestoPeMachine $p } catch { $m = "not a PE file: $($_.Exception.Message)" }
    }
    $out[$k] = [ordered]@{ path = $p; machine = $m }
  }
  return $out
}

# Puts Strawberry Perl and the 7-Zip CLI ahead of everything else on PATH (the
# packaging step calls `perl` and `7z` by name) and records the vcpkg root.
function Use-PrestoToolEnv([string] $VcpkgRoot, [string] $SevenZipDir, [string] $PerlRoot = 'C:\Strawberry') {
  if (-not $VcpkgRoot) { $VcpkgRoot = $env:VCPKG_INSTALLATION_ROOT }
  if (-not $VcpkgRoot) { throw 'Pass -VcpkgRoot or set VCPKG_ROOT' }
  foreach ($lib in 'libcurl.lib', 'libssl.lib', 'libcrypto.lib', 'libzs.lib') {
    if (-not (Test-Path (Join-Path $VcpkgRoot "installed\$script:PrestoTriplet\lib\$lib"))) {
      throw "$script:PrestoTriplet $lib is missing under $VcpkgRoot"
    }
  }
  $env:PRESTO_VCPKG_ROOT = (Resolve-Path $VcpkgRoot).Path
  $prepend = @("$PerlRoot\perl\bin", "$PerlRoot\c\bin")
  if ($SevenZipDir) { $prepend = @((Resolve-Path $SevenZipDir).Path) + $prepend }
  $env:PATH = ($prepend -join ';') + ';' + $env:PATH
  $seven = Get-Command 7z.exe -ErrorAction SilentlyContinue
  if (-not $seven) { throw '7z.exe is not on PATH; pass -SevenZipDir (the skin and dictionary ZIPs need it)' }
  $env:PRESTO_7Z_DIR = Split-Path $seven.Source -Parent
  & perl -MXML::Twig -e 1
  if ($LASTEXITCODE -ne 0) { throw 'perl with XML::Twig is not first on PATH' }
}

function Get-PrestoToolVersions {
  $vs = Find-PrestoVsInstall
  $vcver = (Get-Content (Join-Path $vs 'VC\Auxiliary\Build\Microsoft.VCToolsVersion.default.txt')).Trim()
  $cl = Join-Path (Find-PrestoMsvcBin) 'cl.exe'
  $clBanner = Invoke-PrestoCapture $cl @() | Select-Object -First 1
  $vcpkgRoot = $env:PRESTO_VCPKG_ROOT
  $vcpkgHead = ''
  if ($vcpkgRoot -and (Test-Path (Join-Path $vcpkgRoot '.git'))) { $vcpkgHead = ((& git -C $vcpkgRoot rev-parse HEAD) -join '') }
  [ordered]@{
    visual_studio = $vs
    visual_studio_version = ((& (Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe') -path $vs -property catalog_productDisplayVersion) -join '')
    msbuild = ((& (Find-PrestoMSBuild) -version -nologo) | Select-Object -Last 1)
    vc_tools = $vcver
    cl = "$clBanner".Trim()
    windows_sdk = (Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\Include' | Sort-Object Name | Select-Object -Last 1).Name
    python = ((& python --version 2>&1) -join '')
    perl = ((& perl -e 'print $^V') -join '')
    xml_twig = ((& perl -MXML::Twig -e 'print $XML::Twig::VERSION') -join '')
    sevenzip = ((& 7z.exe i 2>&1) | Where-Object { "$_" -match '^7-Zip' } | Select-Object -First 1) -as [string]
    sevenzip_path = (Get-Command 7z.exe).Source
    vcpkg_root = $vcpkgRoot
    vcpkg_commit = $vcpkgHead
    vcpkg_arm64_windows_static = @(Get-ChildItem (Join-Path $vcpkgRoot 'installed\vcpkg\info') -Filter "*_$script:PrestoTriplet.list" |
        ForEach-Object { $_.BaseName -replace "_$script:PrestoTriplet`$", '' })
    vcpkg_libs_sha256 = [ordered]@{} + (Get-PrestoVcpkgLibHashes $vcpkgRoot)
  }
}

function Get-PrestoVcpkgLibHashes([string] $VcpkgRoot) {
  $h = [ordered]@{}
  foreach ($lib in 'libcurl.lib', 'libssl.lib', 'libcrypto.lib', 'libzs.lib') {
    $p = Join-Path $VcpkgRoot "installed\$script:PrestoTriplet\lib\$lib"
    if (Test-Path $p) { $h[$lib] = (Get-FileHash $p -Algorithm SHA256).Hash }
  }
  return $h
}

# Runs a native command and returns its output lines (stdout and stderr) as
# strings, without letting Windows PowerShell 5.1 turn stderr into errors.
function Invoke-PrestoCapture([string] $Exe, [string[]] $Arguments) {
  $prev = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try { & $Exe @Arguments 2>&1 | ForEach-Object { "$_" } }
  finally { $ErrorActionPreference = $prev }
}

# Runs a native command with its output in a UTF-8 log; returns the exit code.
function Invoke-PrestoToLog([string] $Exe, [string[]] $Arguments, [string] $Log) {
  $prev = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    & $Exe @Arguments 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath $Log -Encoding utf8
    return $LASTEXITCODE
  }
  finally { $ErrorActionPreference = $prev }
}

function Assert-PrestoName([string] $Value, [string] $Parameter) {
  if ($Value -cnotmatch '\A[A-Za-z0-9][A-Za-z0-9._-]{0,63}\z' -or $Value.EndsWith('.') -or
      $Value -match '^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(\.|$)') {
    throw "-$Parameter must be a single directory name of letters, digits, '.', '_' or '-': '$Value'"
  }
}

function Resolve-PrestoContainedPath([string] $Path, [string] $Root) {
  $rootFull = [IO.Path]::GetFullPath($Root).TrimEnd('\')
  $full = [IO.Path]::GetFullPath($Path).TrimEnd('\')
  if (-not $full.StartsWith($rootFull + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw "refusing to use ${full}: it is not inside $rootFull"
  }
  for ($p = $full; $p.Length -ge $rootFull.Length; $p = [IO.Path]::GetDirectoryName($p)) {
    $item = Get-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue
    if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
      throw "refusing to use ${full}: $p is a junction or symbolic link"
    }
  }
  return $full
}

# Recursive delete that tolerates transient "directory is not empty" and
# sharing errors (antivirus or indexer scans right after a build). .NET's
# recursive delete unlinks junctions inside the tree instead of following them
# (scripts/test_cleanup_guards.ps1 checks this).
function Remove-PrestoTree([string] $Path, [Parameter(Mandatory)] [string] $Root) {
  $Path = Resolve-PrestoContainedPath $Path $Root
  for ($i = 1; $i -le 6; $i++) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    try { [IO.Directory]::Delete($Path, $true) } catch {
      if ($i -eq 6) { throw "could not remove ${Path}: $($_.Exception.Message)" }
      Start-Sleep -Seconds (2 * $i)
    }
  }
}

# The PowerShell executable running this script, for child scripts (pwsh on
# CI, Windows PowerShell 5.1 where pwsh is not installed).
function Get-PrestoShell { return (Get-Process -Id $PID).Path }
