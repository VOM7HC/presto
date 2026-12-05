<#
.SYNOPSIS
  Edits one canonical file that other sources include or import, builds, and
  reports which watched outputs were rebuilt; then checks that an unchanged
  build is a no-op, restores the file and builds once more.

.DESCRIPTION
  Run it against a disposable checkout: it edits that checkout's canonical
  tree. -Watch globs are relative to the port's out/release directory.

.EXAMPLE
  powershell -File scripts/test_include_tracking.ps1 -Port C:\pw\a64\edit\reunify\windows_arm64 -Label idl `
    -File platforms/windows/IDL/IAccessible2/IA2CommonTypes.idl `
    -Watch 'build/Opera.dir/Release/*.obj', 'build/bin/Release/Opera.dll' -Output idl.json
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory)] [string] $Port,
  [Parameter(Mandatory)] [string] $File,
  [Parameter(Mandatory)] [string[]] $Watch,
  [Parameter(Mandatory)] [string] $Label,
  [string] $Output = ''
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'toolenv.ps1')
$Port = (Resolve-Path $Port).Path
$canonical = Split-Path (Split-Path $Port -Parent) -Parent
$ws = Join-Path $Port 'out\release'
$target = Join-Path $canonical $File
$build = Join-Path $Port 'scripts\build.ps1'
$Watch = $Watch -split ','

function Get-Watched {
  $m = [ordered]@{}
  foreach ($g in $Watch) {
    Get-ChildItem (Join-Path $ws $g) -File -ErrorAction SilentlyContinue | Sort-Object FullName |
      ForEach-Object { $m[$_.FullName.Substring($ws.Length + 1)] = $_.LastWriteTimeUtc.Ticks }
  }
  return $m
}
function Get-Changed($Before, $After) {
  , @($After.Keys | Where-Object { $Before[$_] -ne $After[$_] })
}
function Invoke-PortBuild([string] $Name) {
  $sw = [Diagnostics.Stopwatch]::StartNew()
  & (Get-PrestoShell) -NoProfile -ExecutionPolicy Bypass -File $build -Label $Name -SkipConfigure | Out-Host
  if ($LASTEXITCODE -ne 0) { throw "build $Name failed ($LASTEXITCODE)" }
  return [int]$sw.Elapsed.TotalSeconds
}

$original = [IO.File]::ReadAllBytes($target)
$marker = '// include tracking test'
$before = Get-Watched
$result = [ordered]@{ file = $File; watched = $before.Count }
try {
  [IO.File]::AppendAllText($target, "`r`n$marker`r`n")
  $result.edit_build_seconds = Invoke-PortBuild "$Label-edit"
  $edited = Get-Watched
  $result.rebuilt_by_edit = Get-Changed $before $edited
  $result.noop_build_seconds = Invoke-PortBuild "$Label-noop"
  $result.changed_by_noop = Get-Changed $edited (Get-Watched)
}
finally {
  [IO.File]::WriteAllBytes($target, $original)
}
$result.restore_build_seconds = Invoke-PortBuild "$Label-restore"
if ($Output) { $result | ConvertTo-Json -Depth 4 | Set-Content $Output }
Write-Host ("{0}: {1} of {2} watched outputs rebuilt by the edit, {3} changed by the unchanged build" -f
  $File, $result.rebuilt_by_edit.Count, $result.watched, $result.changed_by_noop.Count)
if ($result.watched -eq 0) { throw "no file matches -Watch $($Watch -join ', ')" }
