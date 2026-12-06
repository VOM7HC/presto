<#
.SYNOPSIS
  Configure, build and stage the Windows ARM64 CMake port with its presets, and
  record the commands, logs, architectures and MSBuild binary log under
  evidence/<Label>.

.EXAMPLE
  powershell -File reunify/windows_arm64/scripts/build.ps1 -Clean -Label cmake-clean -VcpkgRoot C:\dev\vcpkg -SevenZipDir 'C:\Program Files\7-Zip'
#>
[CmdletBinding()]
param(
  [string] $Label = 'cmake',
  [switch] $Clean,
  [switch] $SkipConfigure,
  [string] $Target = '',
  [string] $VcpkgRoot = $env:VCPKG_ROOT,
  [string] $SevenZipDir = $env:PRESTO_7Z_DIR,
  [string] $CMake = $env:PRESTO_CMAKE
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'toolenv.ps1')

Assert-PrestoName $Label 'Label'
$port = Split-Path $PSScriptRoot -Parent
$workspace = Join-Path $port 'out\release'
$evidence = Resolve-PrestoContainedPath (Join-Path $workspace "evidence\$Label") $workspace
$arch = Assert-PrestoNativeArm64
$CMake = Find-PrestoCMake $CMake
$cmakeVersion = ((& $CMake --version) | Select-Object -First 1)
if ($VcpkgRoot) { $env:VCPKG_ROOT = (Resolve-Path $VcpkgRoot).Path }
if ($SevenZipDir) { $env:PRESTO_7Z_DIR = (Resolve-Path $SevenZipDir).Path }

if ($Clean) {
  $cleanDirs = foreach ($d in 'source', 'build', 'stage', 'packages') { Resolve-PrestoContainedPath (Join-Path $workspace $d) $workspace }
  foreach ($p in $cleanDirs) {
    if (Test-Path $p) { Write-Host "removing $p"; Remove-PrestoTree $p $workspace }
  }
}
Remove-PrestoTree $evidence $workspace
New-Item -ItemType Directory -Force $evidence | Out-Null

$commands = New-Object System.Collections.Generic.List[string]
function Invoke-Step([string] $Name, [string[]] $Arguments) {
  $log = Join-Path $evidence "$Name.log"
  $commands.Add("[$Name] (cwd $port) `"$CMake`" " + ($Arguments -join ' '))
  $sw = [Diagnostics.Stopwatch]::StartNew()
  Push-Location $port
  try { $rc = Invoke-PrestoToLog $CMake $Arguments $log } finally { Pop-Location }
  $commands.Add("[$Name] exit $rc in $([int]$sw.Elapsed.TotalSeconds)s")
  $commands | Set-Content (Join-Path $evidence 'commands.txt')
  if ($rc -ne 0) {
    Get-Content $log | Select-String -Pattern 'error' | Select-Object -First 20 | ForEach-Object { Write-Host $_.Line }
    throw "$Name failed with exit code $rc (see $log)"
  }
  Write-Host "$Name ok ($([int]$sw.Elapsed.TotalSeconds)s)"
}

if (-not $SkipConfigure) { Invoke-Step configure @('--preset', 'release') }
$buildArgs = @('--build', '--preset', 'release', '--parallel')
if ($Target) { $buildArgs += @('--target', $Target) }
$buildArgs += @('--', '-nologo', '-v:minimal', "-bl:$(Join-Path $evidence 'msbuild.binlog')")
Invoke-Step build $buildArgs

# Copy the setup records of this run next to the logs.
$state = Join-Path $workspace 'build\presto_setup'
foreach ($f in 'generation.json', 'inventory-summary.json', 'state.json', 'generated-files.txt', 'inventory.cmake') {
  if (Test-Path (Join-Path $state $f)) { Copy-Item (Join-Path $state $f) $evidence }
}
if (Test-Path (Join-Path $state 'logs')) { Copy-Item -Recurse (Join-Path $state 'logs') (Join-Path $evidence 'generator-logs') }
# The Visual Studio generator records the compiler it detected outside the cache.
$compiler = ''
$probe = Get-ChildItem (Join-Path $workspace 'build\CMakeFiles') -Recurse -Filter 'CMakeCXXCompiler.cmake' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($probe) {
  $hit = Select-String -Path $probe.FullName -Pattern '^set\(CMAKE_CXX_COMPILER "(.*)"\)$' | Select-Object -First 1
  if ($hit) { $compiler = $hit.Matches[0].Groups[1].Value }
}
$info = [ordered]@{ cmake = $CMake; cmake_version = $cmakeVersion; workspace = $workspace; clean = [bool]$Clean
  vcpkg_root = $env:VCPKG_ROOT; sevenzip_dir = $env:PRESTO_7Z_DIR; architecture = $arch; cxx_compiler = $compiler
  build_processes = Get-PrestoBuildProcessArchitectures $CMake }
$info | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $evidence 'build-info.json')
# Success: report 0 explicitly, whatever exit code the last native tool left.
exit 0
