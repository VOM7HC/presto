<#
.SYNOPSIS
  Diagnostic: build the legacy MSBuild product from the same absolute source
  path the CMake build compiles (out/release/source).

.DESCRIPTION
  MSVC embeds the source path in objects (anonymous-namespace names are derived
  from it, and __FILE__ strings contain it), and LTCG lays out code from those
  objects. Building legacy from the CMake snapshot path removes that variable,
  so any remaining difference between the two products comes from the build
  definitions. The CMake snapshot is parked next to the workspace while a fresh
  mirror of the canonical tracked files occupies its path; it is restored
  afterwards. Results go to evidence/<Name>.
#>
[CmdletBinding()]
param(
  [string] $Name = 'legacy-samepath',
  [string] $VcpkgRoot = $env:VCPKG_ROOT,
  [string] $SevenZipDir = $env:PRESTO_7Z_DIR
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'toolenv.ps1')
Assert-PrestoName $Name 'Name'
$port = Split-Path $PSScriptRoot -Parent
$canonical = Split-Path (Split-Path $port -Parent) -Parent
$workspace = Join-Path $port 'out\release'
$src = Join-Path $workspace 'source'
$hold = Join-Path $workspace 'source.cmake-hold'
$state = Join-Path $workspace "evidence\$Name-sync-state"
if (Test-Path $hold) { throw "$hold already exists; restore it to $src first" }

Rename-Item $src (Split-Path $hold -Leaf)
try {
  python (Join-Path $PSScriptRoot 'presto_setup.py') sync --canonical $canonical --snapshot $src --state $state
  if ($LASTEXITCODE -ne 0) { throw 'sync failed' }
  & (Join-Path $PSScriptRoot 'legacy_build.ps1') -Worktree $src -Evidence (Join-Path $workspace 'evidence') -Name $Name `
    -VcpkgRoot $VcpkgRoot -SevenZipDir $SevenZipDir
  # Keep the per-project command records of this legacy build for cmdlines.py.
  $tl = Join-Path $workspace "evidence\$Name\tlogs"
  Get-ChildItem $src -Recurse -Filter '*.command.*.tlog' | Where-Object FullName -notmatch 'selftest' | ForEach-Object {
    $rel = $_.FullName.Substring($src.Length + 1)
    $dst = Join-Path $tl $rel
    New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
    Copy-Item $_.FullName $dst
  }
  foreach ($f in 'VS_Output_ARM64\Release\Opera.map', 'VS_Output_ARM64\Release\OperaMAPI.map', 'VS_Output_ARM64\Release\opera_plugin_wrapper.map', 'VS_Output_ARM64\Release\Opera.exe.map') {
    if (Test-Path (Join-Path $src $f)) { Copy-Item (Join-Path $src $f) (Join-Path $workspace "evidence\$Name") }
  }
}
finally {
  Remove-PrestoTree $src $workspace
  Rename-Item $hold (Split-Path $src -Leaf)
}
# Success: report 0 explicitly, whatever exit code the last native tool left.
exit 0
