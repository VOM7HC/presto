<#
.SYNOPSIS
  Incremental-build edit tests for the Windows ARM64 CMake port, run in a
  disposable workspace so the canonical checkout is never edited.

.DESCRIPTION
  Creates a detached Git worktree of the canonical checkout's HEAD (with Git
  hooks disabled, like a CI checkout), copies this port into it, and in that
  workspace:
    1. builds and stages from an empty out/release (build.ps1 -Clean)
    2. deletes generated sources from its snapshot (a jumbo unit, an included
       header and a message source); the next build must regenerate them in
       the same invocation and succeed
    3. edits a source manifest in its canonical tree (modules/idle/module.sources,
       src/idle_module.cpp moved out of the jumbo unit); the next build must
       reconfigure, regenerate, change the inventory and compile the file on
       its own in the same invocation
    4. restores the manifest (bytes and timestamp); the next build must return
       to the original inventory, and the workspace's canonical tree must
       match its fingerprint from before the edits
  Results go to <Evidence>/edit-tests (checks.json, logs). The canonical
  checkout must have no tracked product modifications (they would not be in
  the worktree). The workspace is removed afterwards unless -Keep is given.

.EXAMPLE
  powershell -File reunify/windows_arm64/scripts/edit_workspace.ps1 -Workspace C:\pw\a64\edit -VcpkgRoot C:\dev\vcpkg -SevenZipDir 'C:\Program Files\7-Zip'
#>
[CmdletBinding()]
param(
  [string] $Workspace = 'C:\pw\a64\edit',
  [string] $Evidence = '',
  [string] $VcpkgRoot = $env:VCPKG_ROOT,
  [string] $SevenZipDir = $env:PRESTO_7Z_DIR,
  [switch] $Keep
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'toolenv.ps1')
$port = Split-Path $PSScriptRoot -Parent
$canonical = Split-Path (Split-Path $port -Parent) -Parent
if (-not $Evidence) { $Evidence = Join-Path $port 'out\release\evidence' }
New-Item -ItemType Directory -Force $Evidence | Out-Null
$out = Join-Path (Resolve-Path $Evidence).Path 'edit-tests'
if (Test-Path $out) { Remove-PrestoTree $out (Split-Path $out -Parent) }
New-Item -ItemType Directory -Force $out | Out-Null
$Workspace = [IO.Path]::GetFullPath($Workspace)
$marker = '.presto-edit-workspace'
$shell = Get-PrestoShell
$arch = Assert-PrestoNativeArm64

$checks = [ordered]@{}
function Set-Check([string] $Name, [bool] $Pass, $Detail) {
  $checks[$Name] = [ordered]@{ pass = $Pass; detail = $Detail }
  Write-Host ("[{0}] {1}" -f ($(if ($Pass) { 'PASS' } else { 'FAIL' }), $Name))
  $checks | ConvertTo-Json -Depth 8 | Set-Content (Join-Path $out 'checks.json')
}
$commands = New-Object System.Collections.Generic.List[string]
function Invoke-Git([string[]] $Arguments) {
  $commands.Add("git " + ($Arguments -join ' '))
  $o = Invoke-PrestoCapture git $Arguments
  if ($LASTEXITCODE -ne 0) { throw "git $($Arguments -join ' ') failed: $($o -join "`n")" }
  return $o
}
function Remove-EditWorkspace {
  if (-not (Test-Path $Workspace)) { return }
  if (-not (Test-Path (Join-Path $Workspace $marker))) { throw "$Workspace exists but is not a disposable edit workspace (no $marker); remove it yourself" }
  Invoke-Git @('-C', $canonical, 'worktree', 'remove', '--force', $Workspace) | Out-Null
  if (Test-Path $Workspace) { Remove-PrestoTree $Workspace (Split-Path $Workspace -Parent) }
  Invoke-Git @('-C', $canonical, 'worktree', 'prune') | Out-Null
}

# Matching inputs: the worktree has HEAD's tracked files, so the canonical
# checkout must not carry tracked product modifications.
$dirty = @(Invoke-Git @('-C', $canonical, 'status', '--porcelain', '--untracked-files=no', '--', '.', ':(exclude)reunify', ':(exclude).github', ':(exclude)document'))
if ($dirty.Count) { throw "the canonical checkout has tracked product modifications (first: $($dirty[0])); commit or stash them first" }
$head = (Invoke-Git @('-C', $canonical, 'rev-parse', 'HEAD')) -join ''

Remove-EditWorkspace
$noHooks = Join-Path (Split-Path $Workspace -Parent) 'nohooks'
New-Item -ItemType Directory -Force $noHooks | Out-Null
Invoke-Git @('-C', $canonical, '-c', "core.hooksPath=$($noHooks -replace '\\','/')", 'worktree', 'add', '--detach', $Workspace, $head) | Out-Null
"disposable edit workspace for reunify/windows_arm64 created from $canonical at $head" | Set-Content (Join-Path $Workspace $marker)
$wsPort = Join-Path $Workspace 'reunify\windows_arm64'
New-Item -ItemType Directory -Force $wsPort | Out-Null
Get-ChildItem $port -Force | Where-Object { $_.Name -ne 'out' } | ForEach-Object { Copy-Item $_.FullName $wsPort -Recurse -Force }
$wsScripts = Join-Path $wsPort 'scripts'
$wsRel = Join-Path $wsPort 'out\release'
$wsEv = Join-Path $wsRel 'evidence'
$snapshot = Join-Path $wsRel 'source'
$state = Join-Path $wsRel 'build\presto_setup'

function Invoke-WsBuild([string] $Label, [switch] $Clean, [switch] $SkipConfigure) {
  $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $wsScripts 'build.ps1'), '-Label', $Label)
  if ($Clean) { $a += '-Clean' }
  if ($SkipConfigure) { $a += '-SkipConfigure' }
  if ($VcpkgRoot) { $a += @('-VcpkgRoot', $VcpkgRoot) }
  if ($SevenZipDir) { $a += @('-SevenZipDir', $SevenZipDir) }
  $commands.Add("[$Label] $shell " + ($a -join ' '))
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $o = Invoke-PrestoCapture $shell $a
  $rc = $LASTEXITCODE
  $commands.Add("[$Label] exit $rc in $([int]$sw.Elapsed.TotalSeconds)s")
  $commands | Set-Content (Join-Path $out 'commands.txt')
  $o | Set-Content (Join-Path $out "$Label.console.log")
  $dst = Join-Path $out $Label
  if (Test-Path (Join-Path $wsEv $Label)) { Copy-Item -Recurse (Join-Path $wsEv $Label) $dst }
  return $rc
}
function Read-Inventory { Get-Content (Join-Path $state 'inventory.cmake') -Raw }
function Read-BuildLog([string] $Label) { Get-Content (Join-Path $wsEv "$Label\build.log") -Raw }

try {
  python -I (Join-Path $PSScriptRoot 'fingerprint.py') take --root $Workspace --output (Join-Path $out 'workspace-before.json') | Out-Host

  # 1. Clean build in the workspace
  $rc = Invoke-WsBuild 'edit-clean' -Clean
  if ($rc -ne 0) { throw "clean build in $Workspace failed ($rc)" }
  $cleanInventory = Read-Inventory
  Set-Check 'disposable workspace: clean configure, build and stage' ($rc -eq 0 -and (Test-Path (Join-Path $wsRel 'stage\Opera.dll'))) @{ workspace = $Workspace; head = $head }

  # 2. Deleted generated sources are regenerated in the same build
  $gen = @('modules/idle/idle_jumbo.cpp', 'adjunct/desktop_util/search/hardcoded_searches.inl', 'adjunct/m2/src/generated/g_message_m2_mapimessage.cpp')
  foreach ($g in $gen) { Remove-Item -LiteralPath (Join-Path $snapshot $g) }
  $rc = Invoke-WsBuild 'regen-missing-generated' -SkipConfigure
  $back = @($gen | Where-Object { Test-Path (Join-Path $snapshot $_) })
  $log = Read-BuildLog 'regen-missing-generated'
  $obj = Join-Path $wsRel 'build\Opera.dir\Release\idle_jumbo.obj'
  Set-Check 'deleted generated sources are regenerated and compiled in the same build' `
    ($rc -eq 0 -and $back.Count -eq $gen.Count -and $log -match 'generated file\(s\) missing' -and (Read-Inventory) -eq $cleanInventory) `
    @{ deleted = $gen; recreated = $back; build_exit = $rc; log_reports_missing = ($log -match 'generated file\(s\) missing'); inventory_unchanged = ((Read-Inventory) -eq $cleanInventory); idle_jumbo_obj = (Test-Path $obj) }

  # 3. Manifest edit in the workspace's canonical tree
  $manifest = Join-Path $Workspace 'modules\idle\module.sources'
  $original = [IO.File]::ReadAllBytes($manifest)
  $originalTime = (Get-Item $manifest).LastWriteTimeUtc
  try {
    $text = [Text.Encoding]::ASCII.GetString($original)
    $edited = $text -replace 'src/idle_module\.cpp', 'src/idle_module.cpp # [no-jumbo]'
    if ($edited -eq $text) { throw 'manifest edit did not apply' }
    [IO.File]::WriteAllBytes($manifest, [Text.Encoding]::ASCII.GetBytes($edited))
    $rc = Invoke-WsBuild 'regen-manifest-change' -SkipConfigure
    $changedInventory = Read-Inventory
    $log = Read-BuildLog 'regen-manifest-change'
    $unitObj = Join-Path $wsRel 'build\Opera.dir\Release\idle_module.obj'
    $detail = [ordered]@{ edit = 'modules/idle/module.sources: src/idle_module.cpp # [no-jumbo]'; build_exit = $rc
      reconfigured = ($log -match 'CMake is re-running'); inventory_changed = ($changedInventory -ne $cleanInventory)
      idle_module_in_inventory = ($changedInventory -match '"modules/idle/src/idle_module\.cpp"')
      idle_module_obj_built = (Test-Path $unitObj)
      snapshot_has_edit = ([IO.File]::ReadAllText((Join-Path $snapshot 'modules\idle\module.sources')) -match 'no-jumbo') }
  }
  finally {
    [IO.File]::WriteAllBytes($manifest, $original)
    (Get-Item $manifest).LastWriteTimeUtc = $originalTime
  }
  Set-Check 'manifest edit reconfigures, regenerates and compiles the new unit in the same build' `
    ($detail.build_exit -eq 0 -and $detail.reconfigured -and $detail.inventory_changed -and $detail.idle_module_in_inventory -and $detail.idle_module_obj_built -and $detail.snapshot_has_edit) $detail

  # 4. Revert
  $rc = Invoke-WsBuild 'regen-manifest-revert'
  Set-Check 'restoring the manifest restores the original inventory' ($rc -eq 0 -and (Read-Inventory) -eq $cleanInventory) @{ build_exit = $rc }

  python -I (Join-Path $PSScriptRoot 'fingerprint.py') take --root $Workspace --output (Join-Path $out 'workspace-after.json') | Out-Host
  python -I (Join-Path $PSScriptRoot 'fingerprint.py') diff --before (Join-Path $out 'workspace-before.json') --after (Join-Path $out 'workspace-after.json') --output (Join-Path $out 'workspace-untouched.json') | Out-Host
  $fp = Get-Content (Join-Path $out 'workspace-untouched.json') -Raw | ConvertFrom-Json
  Set-Check "disposable workspace's canonical sources are intact after the edits" ([bool]$fp.untouched) @{ added = $fp.added; removed = $fp.removed; changed = $fp.changed }
}
finally {
  [ordered]@{ workspace = $Workspace; head = $head; canonical = $canonical; architecture = $arch; kept = [bool]$Keep } |
    ConvertTo-Json -Depth 4 | Set-Content (Join-Path $out 'edit-info.json')
  if (-not $Keep) { Remove-EditWorkspace }
}
$failed = @($checks.GetEnumerator() | Where-Object { -not $_.Value.pass } | ForEach-Object Key)
Write-Host "$($checks.Count - $failed.Count)/$($checks.Count) edit checks passed"
if ($failed.Count) { exit 1 }
# Success: report 0 explicitly, whatever exit code the last native tool left.
exit 0
