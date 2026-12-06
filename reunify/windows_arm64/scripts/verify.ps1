<#
.SYNOPSIS
  Stage 1 Windows ARM64 acceptance checks for the CMake port.

.DESCRIPTION
  Runs on a native Windows ARM64 host, after legacy_build.ps1 has produced the
  legacy MSBuild reference (evidence/legacy) on the same host with the same
  inputs, MSVC, SDK and vcpkg dependencies. In order, recording every result in
  out/release/evidence/checks.json:
    1. canonical-tree fingerprint (before)
    2. clean configure + build + stage from an empty out/release
    3. Release|ARM64 item inventory equals the legacy worktree's
    4. the clean stage is copied to evidence/cmake/stage (the exact tree that
       every later comparison, smoke test and CI upload uses) and digested
    5. staged required files, PE machine 0xAA64 for every EXE/DLL, no x64-only
       payloads, `7z t` on the skin and dictionary ZIPs
    6. PE machine types of the build output trees (legacy workflow coverage)
    7. `dumpbin /headers` of the CMake libraries, against the legacy
       workflow's library roots
    8. compiled resources byte-identical; every legacy compile, lib, link, rc
       and MIDL step has a CMake counterpart with the same switches
    9. unchanged rebuild: no compile, link or restage
   10. edit tests in a disposable workspace (edit_workspace.ps1): deleted
       generated sources and a manifest edit regenerate in the same invocation
   11. canonical-tree fingerprint (after): untouched
   12. comparison with the legacy stage: paths, sizes, SHA-256, PE headers,
       imports and exports, ZIP entries, resources
   13. Win32-thread ECMAScript stack switch linked in both products
   14. loopback HTML/JavaScript/layout smoke test of both staged products with
       separate -pd profiles
   15. the comparison copy is unchanged by the tests (digest)
#>
[CmdletBinding()]
param(
  [string] $LegacyWorktree = 'C:\pw\a64\leg',
  [string] $EditWorkspace = 'C:\pw\a64\edit',
  [string] $VcpkgRoot = $env:VCPKG_ROOT,
  [string] $SevenZipDir = $env:PRESTO_7Z_DIR,
  [switch] $SkipClean,
  [switch] $SkipEditTests,
  # Re-run only the comparison, stack-switch and smoke steps on an existing clean build.
  [switch] $CompareOnly
)
$ErrorActionPreference = 'Stop'
$scripts = $PSScriptRoot
. (Join-Path $scripts 'toolenv.ps1')
$port = Split-Path $scripts -Parent
$canonical = Split-Path (Split-Path $port -Parent) -Parent
$ws = Join-Path $port 'out\release'
$ev = Join-Path $ws 'evidence'
$stage = Join-Path $ws 'stage'
$build = Join-Path $ws 'build'
$snapshot = Join-Path $ws 'source'
$legacyEv = Join-Path $ev 'legacy'
$cmp = Join-Path $ev 'compare'
$cmakeCopy = Join-Path $ev 'cmake\stage'
New-Item -ItemType Directory -Force $cmp | Out-Null
$arch = Assert-PrestoNativeArm64
Use-PrestoToolEnv -VcpkgRoot $VcpkgRoot -SevenZipDir $SevenZipDir
$VcpkgRoot = $env:PRESTO_VCPKG_ROOT
$SevenZipDir = $env:PRESTO_7Z_DIR
$sevenZip = Join-Path $SevenZipDir '7z.exe'
$msbuild = Find-PrestoMSBuild
$dumpbin = Find-PrestoDumpbin
$LegacyWorktree = (Resolve-Path $LegacyWorktree).Path
if (-not (Test-Path (Join-Path $legacyEv 'stage\Opera.dll'))) { throw "no legacy reference in $legacyEv; run legacy_build.ps1 first" }

$checksFile = Join-Path $ev 'checks.json'
$checks = [ordered]@{}
if ($CompareOnly -and (Test-Path $checksFile)) {
  # Keep the results of the earlier full run; the steps below replace theirs.
  $prev = Get-Content $checksFile -Raw | ConvertFrom-Json
  foreach ($p in $prev.PSObject.Properties) { $checks[$p.Name] = $p.Value }
}
function Set-Check([string] $Name, [bool] $Pass, $Detail) {
  $checks[$Name] = [ordered]@{ pass = $Pass; detail = $Detail }
  Write-Host ("[{0}] {1}" -f ($(if ($Pass) { 'PASS' } else { 'FAIL' }), $Name))
  $checks | ConvertTo-Json -Depth 10 | Set-Content $checksFile
}
$commands = New-Object System.Collections.Generic.List[string]
function Write-Commands { $commands | Set-Content (Join-Path $ev 'verify-commands.txt') }
function Invoke-Py([string[]] $Arguments, [switch] $AllowFail) {
  $commands.Add("python -I " + ($Arguments -join ' ')); Write-Commands
  $o = Invoke-PrestoCapture python (@('-I') + $Arguments)
  $rc = $LASTEXITCODE
  $o | ForEach-Object { Write-Host $_ }
  if ($rc -ne 0 -and -not $AllowFail) { throw "python $($Arguments -join ' ') failed ($rc)" }
  return $rc
}
# Folds a checks.py result file (a list of {check, pass, detail}) into checks.json.
function Import-PyChecks([string] $File) {
  foreach ($r in @(Read-JsonList $File)) { Set-Check $r.check ([bool]$r.pass) $r.detail }
}
function Invoke-Checks([string] $Name, [string[]] $Arguments) {
  $out = Join-Path $cmp "$Name.json"
  Invoke-Py (@((Join-Path $scripts 'checks.py')) + $Arguments + @('--output', $out)) -AllowFail | Out-Null
  Import-PyChecks $out
}
function Invoke-Build([string] $Label, [switch] $Clean, [switch] $SkipConfigure) {
  $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $scripts 'build.ps1'), '-Label', $Label, '-VcpkgRoot', $VcpkgRoot, '-SevenZipDir', $SevenZipDir)
  if ($Clean) { $a += '-Clean' }
  if ($SkipConfigure) { $a += '-SkipConfigure' }
  $shell = Get-PrestoShell
  $commands.Add("$shell " + ($a -join ' ')); Write-Commands
  & $shell @a
  if ($LASTEXITCODE -ne 0) { throw "build $Label failed ($LASTEXITCODE)" }
}
function Get-Mtimes([string[]] $Dirs) {
  $m = @{}
  foreach ($d in $Dirs) {
    Get-ChildItem $d -Recurse -File -ErrorAction SilentlyContinue | ForEach-Object { $m[$_.FullName] = $_.LastWriteTimeUtc.Ticks }
  }
  return $m
}
function Read-Json([string] $Path) { Get-Content $Path -Raw | ConvertFrom-Json }
# Windows PowerShell 5.1's ConvertFrom-Json writes a JSON list to the pipeline as
# one array object, so @(... | ConvertFrom-Json) would hold a single element.
# Returning the array from a function unrolls it.
function Read-JsonList([string] $Path) { $list = Get-Content $Path -Raw | ConvertFrom-Json; return $list }

Push-Location $canonical
try {
  if (-not $CompareOnly) {
    # 1. Canonical fingerprint before
    Invoke-Py @((Join-Path $scripts 'fingerprint.py'), 'take', '--root', $canonical, '--output', (Join-Path $ev 'canonical-before.json')) | Out-Null

    # 2. Clean build from an empty workspace
    if (-not $SkipClean) { Invoke-Build -Label 'clean-build' -Clean }
    $clean = Read-Json (Join-Path $ev 'clean-build\build-info.json')
    Set-Check 'native ARM64 host and ARM64 build processes' (
      $clean.architecture.os_architecture -eq 'Arm64' -and $clean.architecture.process_architecture -eq 'Arm64' -and
      $clean.cxx_compiler -match '/Hostarm64/arm64/cl\.exe$') @{ architecture = $clean.architecture; cxx_compiler = $clean.cxx_compiler; build_processes = $clean.build_processes }

    # 3. Release|ARM64 inventory
    Invoke-Checks 'inventory' @('inventory', '--legacy-root', $LegacyWorktree, '--snapshot', $snapshot, '--inventory', (Join-Path $build 'presto_setup\inventory.cmake'))
    $summary = Read-Json (Join-Path $build 'presto_setup\inventory-summary.json')
    Set-Check 'solution Release|ARM64 builds exactly the ported projects' ($null -ne $summary.solution) $summary.solution

    # 4. The comparison copy of the clean stage
    Remove-PrestoTree (Split-Path $cmakeCopy) $ev
    New-Item -ItemType Directory -Force (Split-Path $cmakeCopy) | Out-Null
    Copy-Item -Recurse $stage $cmakeCopy
    Invoke-Py @((Join-Path $scripts 'checks.py'), 'digest', '--tree', $cmakeCopy, '--output', (Join-Path $ev 'cmake\stage-digest.json')) | Out-Null
    Invoke-Py @((Join-Path $scripts 'checks.py'), 'digest', '--tree', $stage, '--output', (Join-Path $ev 'cmake\workspace-stage-digest.json')) | Out-Null
    $d1 = Read-Json (Join-Path $ev 'cmake\stage-digest.json'); $d2 = Read-Json (Join-Path $ev 'cmake\workspace-stage-digest.json')
    Set-Check 'evidence/cmake/stage is an exact copy of the clean stage' ($d1.digest -eq $d2.digest) @{ copy = $d1; stage = $d2 }

    # 5. Stage checks
    Invoke-Py @((Join-Path $scripts 'compare.py'), 'inventory', '--tree', $cmakeCopy, '--output', (Join-Path $cmp 'inventory-cmake.json'), '--sevenzip', $sevenZip) | Out-Null
    Invoke-Checks 'stage-cmake' @('stage', '--inventory', (Join-Path $cmp 'inventory-cmake.json'))

    # 6. PE machine types of the output trees (legacy workflow: Release and VS_Output_ARM64\Release)
    Invoke-Checks 'pe-tree' @('pe-tree', '--dir', "cmake stage=$cmakeCopy", '--dir', "cmake build/bin/Release=$(Join-Path $build 'bin\Release')")

    # 7. COFF library members (legacy workflow: dumpbin /headers over its three library roots)
    Invoke-Checks 'libs' @('libs', '--dumpbin', $dumpbin,
      '--root', "legacy=$(Join-Path $LegacyWorktree 'VS_Output_ARM64\Release')",
      '--root', "legacy=$(Join-Path $LegacyWorktree 'adjunct\autoupdate\autoupdate_checker\Output\ARM64')",
      '--root', "legacy=$(Join-Path $LegacyWorktree 'platforms\media_backends\libvpx\build\opera\msvc2010\Release\ARM64')",
      '--root', "cmake=$(Join-Path $build 'bin\Release')",
      '--root', "cmake=$(Join-Path $build 'autoupdate_lib\Release')",
      '--root', "cmake=$(Join-Path $build 'Release')")

    # 8. Resources and command lines of the clean build
    $res = @(
      @('Opera', 'opera\opera.res', 'Opera.dir\Release\opera.res'),
      @('plugin_wrapper', 'plugin_wrapper\plugin_wrapper.res', 'plugin_wrapper.dir\Release\plugin_wrapper.res'),
      @('desktop_starter', 'desktop_starter\ods.res', 'desktop_starter.dir\Release\ods.res'))
    $resResults = foreach ($r in $res) {
      $lp = Join-Path $LegacyWorktree "VS_Output_ARM64\Release\temp\$($r[1])"; $cp = Join-Path $build $r[2]
      $a = if (Test-Path $lp) { (Get-FileHash $lp -Algorithm SHA256).Hash } else { 'missing' }
      $b = if (Test-Path $cp) { (Get-FileHash $cp -Algorithm SHA256).Hash } else { 'missing' }
      [ordered]@{ project = $r[0]; legacy = $lp; cmake = $cp; legacy_sha256 = $a; cmake_sha256 = $b; equal = ($a -eq $b -and $a -ne 'missing') }
    }
    Set-Check 'compiled resources (.res) are byte-identical to legacy' (@($resResults | Where-Object { -not $_.equal }).Count -eq 0) @($resResults)

    $replay = Join-Path $ev 'clean-build\msbuild-detailed.log'
    $legacyReplay = Join-Path $legacyEv 'msbuild-detailed.log'
    foreach ($pair in @(@((Join-Path $ev 'clean-build\msbuild.binlog'), $replay), @((Join-Path $legacyEv 'msbuild.binlog'), $legacyReplay))) {
      $commands.Add("`"$msbuild`" $($pair[0]) -noconlog -flp:v=detailed;logfile=$($pair[1])"); Write-Commands
      Invoke-PrestoCapture $msbuild @($pair[0], '-noconlog', "-flp:v=detailed;logfile=$($pair[1])") | Out-Null
    }
    Invoke-Py @((Join-Path $scripts 'cmdlines.py'), '--legacy-root', $LegacyWorktree, '--cmake-build', $build, '--snapshot', $snapshot,
      '--vcpkg-root', $VcpkgRoot, '--legacy-log', $legacyReplay, '--cmake-log', $replay, '--output', (Join-Path $cmp 'commandlines.json')) -AllowFail | Out-Null
    Invoke-Py @((Join-Path $scripts 'link_order.py'), '--a', "legacy=$legacyReplay", '--b', "cmake=$replay", '--marker', 'opera.res', '--output', (Join-Path $cmp 'opera-link-order.json')) -AllowFail | Out-Null
    $cl = Read-Json (Join-Path $cmp 'commandlines.json')
    $unmatched = @($cl.details.legacy_only) + @($cl.details.cmake_only) | Where-Object { $_ }
    Set-Check 'every legacy compile, lib, link, rc and MIDL step has a CMake counterpart' ($unmatched.Count -eq 0) @{ unmatched = $unmatched; summary = $cl.summary }
    Set-Check 'compile, lib, link, rc and MIDL switches match legacy (apart from the documented generator differences)' ([bool]$cl.summary_status.switches_match) @{ status = $cl.summary_status; patterns = $cl.difference_patterns }

    # 9. Unchanged rebuild
    $watch = @((Join-Path $build 'bin'), (Join-Path $build 'Release'), $stage) + @(Get-ChildItem $build -Directory -Filter '*.dir' | ForEach-Object FullName) +
      @((Join-Path $build 'autoupdate_lib'))
    $before = Get-Mtimes $watch
    $stampBefore = (Get-Item (Join-Path $build 'stage.stamp')).LastWriteTimeUtc
    Invoke-Build -Label 'incremental-noop' -SkipConfigure
    $after = Get-Mtimes $watch
    $changed = @($after.Keys | Where-Object { -not $before.ContainsKey($_) -or $before[$_] -ne $after[$_] } | Sort-Object |
      Where-Object { $_ -notmatch '\\[^\\]+\.tlog\\|\.lastbuildstate$|\.recipe$|\.FileListAbsolute\.txt$|\.log$' })
    $stampAfter = (Get-Item (Join-Path $build 'stage.stamp')).LastWriteTimeUtc
    $noopLog = Get-Content (Join-Path $ev 'incremental-noop\build.log') -Raw
    Set-Check 'unchanged rebuild reuses all outputs (no compile, link or restage)' ($changed.Count -eq 0 -and $stampBefore -eq $stampAfter -and $noopLog -notmatch 'CMake is re-running') @{
      changed_outputs = $changed; stage_stamp_unchanged = ($stampBefore -eq $stampAfter); reconfigured = ($noopLog -match 'CMake is re-running') }

    # 10. Edit tests in a disposable workspace
    if (-not $SkipEditTests) {
      $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $scripts 'edit_workspace.ps1'), '-Workspace', $EditWorkspace,
        '-Evidence', $ev, '-VcpkgRoot', $VcpkgRoot, '-SevenZipDir', $SevenZipDir)
      $shell = Get-PrestoShell
      $commands.Add("$shell " + ($a -join ' ')); Write-Commands
      & $shell @a
      $editChecks = Read-Json (Join-Path $ev 'edit-tests\checks.json')
      foreach ($p in $editChecks.PSObject.Properties) { Set-Check "edit test: $($p.Name)" ([bool]$p.Value.pass) $p.Value.detail }
    }

    # 11. Canonical fingerprint after
    Invoke-Py @((Join-Path $scripts 'fingerprint.py'), 'take', '--root', $canonical, '--output', (Join-Path $ev 'canonical-after.json')) | Out-Null
    Invoke-Py @((Join-Path $scripts 'fingerprint.py'), 'diff', '--before', (Join-Path $ev 'canonical-before.json'), '--after', (Join-Path $ev 'canonical-after.json'), '--output', (Join-Path $ev 'canonical-untouched.json')) -AllowFail | Out-Null
    $fp = Read-Json (Join-Path $ev 'canonical-untouched.json')
    Set-Check 'canonical sources untouched by the builds and tests' ([bool]$fp.untouched) @{ files = $fp.files; added = $fp.added; removed = $fp.removed; changed = $fp.changed }
  }

  # 12. Comparison with the legacy stage
  Invoke-Py @((Join-Path $scripts 'compare.py'), 'inventory', '--tree', (Join-Path $legacyEv 'stage'), '--output', (Join-Path $cmp 'inventory-legacy.json'), '--sevenzip', $sevenZip) | Out-Null
  Invoke-Checks 'stage-legacy' @('stage', '--inventory', (Join-Path $cmp 'inventory-legacy.json'))
  Invoke-Py @((Join-Path $scripts 'compare.py'), 'diff', '--a', "legacy=$(Join-Path $cmp 'inventory-legacy.json')", '--b', "cmake=$(Join-Path $cmp 'inventory-cmake.json')", '--output', (Join-Path $cmp 'legacy-vs-cmake.json')) | Out-Null
  Invoke-Checks 'diff' @('diff', '--diff', (Join-Path $cmp 'legacy-vs-cmake.json'))

  # 13. Stack switch
  Invoke-Checks 'stackswitch' @('stackswitch', '--map', "legacy=$(Join-Path $LegacyWorktree 'VS_Output_ARM64\Release\Opera.map')", '--map', "cmake=$(Join-Path $build 'bin\Release\Opera.map')")

  # 14. Smoke test of both staged products, each with its own -pd profile
  Invoke-Py @((Join-Path $scripts 'smoke.py'), '--work', (Join-Path $ev 'smoke'), '--output', (Join-Path $ev 'smoke\smoke.json'),
    '--product', "legacy=$(Join-Path $legacyEv 'stage')", '--product', "cmake=$cmakeCopy") -AllowFail | Out-Null
  $smoke = @(Read-JsonList (Join-Path $ev 'smoke\smoke.json'))
  Set-Check 'loopback HTML, JavaScript and layout smoke test passes for legacy and CMake (separate -pd profiles)' (
    $smoke.Count -eq 2 -and @($smoke | Where-Object { -not $_.passed }).Count -eq 0) @($smoke | ForEach-Object { [ordered]@{ product = $_.product; passed = $_.passed; title = ($_.window_titles -join ' | '); profile = $_.profile; exit = $_.exit_code } })

  # 15. The comparison copy is the clean stage, unchanged by the tests
  Invoke-Py @((Join-Path $scripts 'checks.py'), 'digest', '--tree', $cmakeCopy, '--output', (Join-Path $ev 'cmake\stage-digest-after.json')) | Out-Null
  $d1 = Read-Json (Join-Path $ev 'cmake\stage-digest.json'); $d3 = Read-Json (Join-Path $ev 'cmake\stage-digest-after.json')
  Set-Check 'evidence/cmake/stage is unchanged by the comparison and smoke tests' ($d1.digest -eq $d3.digest) @{ before = $d1.digest; after = $d3.digest; files = $d3.files }
}
finally { Pop-Location }

[ordered]@{ architecture = $arch; legacy_worktree = $LegacyWorktree; vcpkg_root = $VcpkgRoot; sevenzip = $sevenZip; msbuild = $msbuild; dumpbin = $dumpbin
  build_processes = Get-PrestoBuildProcessArchitectures; toolchain = Get-PrestoToolVersions } | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $ev 'verify-info.json')
$failed = @($checks.GetEnumerator() | Where-Object { -not $_.Value.pass } | ForEach-Object Key)
Write-Host "`n$($checks.Count - $failed.Count)/$($checks.Count) checks passed"
if ($failed.Count) { $failed | ForEach-Object { Write-Host "FAILED: $_" }; exit 1 }
# Success: report 0 explicitly, whatever exit code the last native tool left.
exit 0
