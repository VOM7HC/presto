<#
.SYNOPSIS
  Stage 1 Windows x64 acceptance checks for the CMake port.

.DESCRIPTION
  Runs, in order, and records every result under out/release/evidence:
    1. canonical-tree fingerprint (before)
    2. clean configure + build + stage from an empty workspace
    3. staged inventory, required files, PE machine types, ZIP integrity
    4. unchanged rebuild: no compile, link or staging work
    5. deleted generated files: regenerated before compilation
    6. manifest change in the canonical tree: reconfigure, regenerate, new
       inventory; then the change is reverted and the build returns to the
       original inventory
    7. canonical-tree fingerprint (after): untouched
    8. comparison with the legacy MSBuild reference (evidence/legacy):
       file inventory, sizes, SHA-256, PE headers/sections/imports/exports,
       ZIP entries, resource files, and compiler/linker command lines
    9. loopback HTML/JavaScript/layout smoke test of both staged products
  The legacy reference is produced first with legacy_build.ps1.
#>
[CmdletBinding()]
param(
  [string] $LegacyWorktree = 'C:\pw\leg',
  [string] $VcpkgRoot = $env:VCPKG_ROOT,
  [string] $SevenZipDir = $env:PRESTO_7Z_DIR,
  [switch] $SkipClean,
  # Re-run only the legacy comparison and smoke steps on an existing clean build.
  [switch] $CompareOnly
)
$ErrorActionPreference = 'Stop'
$scripts = $PSScriptRoot
$port = Split-Path $scripts -Parent
$canonical = Split-Path (Split-Path $port -Parent) -Parent
$ws = Join-Path $port 'out\release'
$ev = Join-Path $ws 'evidence'
$stage = Join-Path $ws 'stage'
$build = Join-Path $ws 'build'
$snapshot = Join-Path $ws 'source'
$legacyEv = Join-Path $ev 'legacy'
$cmp = Join-Path $ev 'compare'
New-Item -ItemType Directory -Force $cmp | Out-Null
if ($SevenZipDir) { $env:PRESTO_7Z_DIR = (Resolve-Path $SevenZipDir).Path }
if ($VcpkgRoot) { $env:VCPKG_ROOT = (Resolve-Path $VcpkgRoot).Path }
$sevenZip = Join-Path $env:PRESTO_7Z_DIR '7z.exe'
. (Join-Path $scripts 'toolenv.ps1')
$msbuild = Find-PrestoMSBuild

$checks = [ordered]@{}
function Set-Check([string] $Name, [bool] $Pass, $Detail) {
  $checks[$Name] = [ordered]@{ pass = $Pass; detail = $Detail }
  Write-Host ("[{0}] {1}" -f ($(if ($Pass) { 'PASS' } else { 'FAIL' }), $Name))
  $checks | ConvertTo-Json -Depth 8 | Set-Content (Join-Path $ev 'checks.json')
}
function Invoke-Py([string[]] $Arguments) {
  & python @Arguments
  if ($LASTEXITCODE -ne 0) { throw "python $($Arguments -join ' ') failed ($LASTEXITCODE)" }
}
function Invoke-Build([string] $Label, [switch] $Clean, [switch] $SkipConfigure) {
  $a = @{ Label = $Label }
  if ($Clean) { $a.Clean = $true }
  if ($SkipConfigure) { $a.SkipConfigure = $true }
  & (Join-Path $scripts 'build.ps1') @a
}
function Get-Mtimes([string[]] $Dirs, [string[]] $Include) {
  $m = @{}
  foreach ($d in $Dirs) {
    Get-ChildItem $d -Recurse -File -Include $Include -ErrorAction SilentlyContinue |
      ForEach-Object { $m[$_.FullName] = $_.LastWriteTimeUtc.Ticks }
  }
  return $m
}
function Compare-Mtimes($Before, $After) {
  $changed = @($After.Keys | Where-Object { -not $Before.ContainsKey($_) -or $Before[$_] -ne $After[$_] } | Sort-Object)
  return $changed
}
function Read-Inventory { Get-Content (Join-Path $build 'presto_setup\inventory.cmake') -Raw }

Push-Location $canonical
try {
  if (-not $CompareOnly) {
  # 1. Canonical fingerprint before
  Invoke-Py @((Join-Path $scripts 'fingerprint.py'), 'take', '--root', $canonical, '--output', (Join-Path $ev 'canonical-before.json'))

  # 2. Clean build from an empty workspace
  if (-not $SkipClean) { Invoke-Build -Label 'clean-build' -Clean }
  $cleanInventory = Read-Inventory
  Copy-Item (Join-Path $build 'presto_setup\inventory-summary.json') (Join-Path $ev 'clean-build\inventory-summary.json') -Force
  $summary = Get-Content (Join-Path $build 'presto_setup\inventory-summary.json') -Raw | ConvertFrom-Json
  Set-Check 'source inventory (700 browser compile items, 123 jumbo units)' `
    ($summary.Opera.compiled -eq 700 -and $summary.Opera.jumbo_units -eq 123) $summary

  # 3. Staged inventory of the clean build, kept as the comparison copy
  $cmakeCopy = Join-Path $ev 'cmake\stage'
  Remove-PrestoTree $cmakeCopy $ws
  New-Item -ItemType Directory -Force (Split-Path $cmakeCopy) | Out-Null
  Copy-Item -Recurse $stage $cmakeCopy
  Invoke-Py @((Join-Path $scripts 'compare.py'), 'inventory', '--tree', $stage, '--output', (Join-Path $cmp 'inventory-cmake.json'), '--sevenzip', $sevenZip)
  $inv = Get-Content (Join-Path $cmp 'inventory-cmake.json') -Raw | ConvertFrom-Json -AsHashtable
  $required = 'opera.exe', 'Opera.dll', 'mapi/OperaMAPI.dll', 'pluginwrapper/opera_plugin_wrapper.exe',
    'updatechecker/opera_autoupdate.exe', 'D3DCompiler_43.dll', 'skin/standard_skin.zip', 'locale/en/en.zip', 'locale/en/en.lng', 'encoding.bin'
  $missing = @($required | Where-Object { -not $inv.inventory.ContainsKey($_) })
  Set-Check 'staged launcher, DLLs, helpers, ZIPs and resources present' ($missing.Count -eq 0) @{ required = $required; missing = $missing; files = $inv.files; bytes = $inv.bytes }
  $pe = @($inv.inventory.GetEnumerator() | Where-Object { $_.Value.kind -eq 'pe' })
  $badPe = @($pe | Where-Object { $_.Value.pe.machine_code -ne '0x8664' } | ForEach-Object Key)
  Set-Check 'all staged PE files are x64 (0x8664)' ($pe.Count -gt 0 -and $badPe.Count -eq 0) @{ pe_files = $pe.Count; not_x64 = $badPe }
  $zips = @($inv.inventory.GetEnumerator() | Where-Object { $_.Value.kind -eq 'zip' })
  $badZip = @($zips | Where-Object { -not ($_.Value.'7z_test_ok' -and $_.Value.zip_python_test) } | ForEach-Object Key)
  Set-Check 'skin and dictionary ZIPs pass 7z t' ($zips.Count -eq 2 -and $badZip.Count -eq 0) @{ zips = @($zips | ForEach-Object { @{ path = $_.Key; entries = $_.Value.zip_entries; sevenzip_ok = $_.Value.'7z_test_ok' } }); failed = $badZip }

  # Command lines and resources of the clean build (before the incremental
  # tests add their own tracking entries).
  # Resource compiler output (.res) byte comparison
  $res = @(
    @('Opera', (Join-Path $LegacyWorktree 'VS_Output\Release\temp\opera\opera.res'), (Join-Path $build 'Opera.dir\Release\opera.res')),
    @('plugin_wrapper', (Join-Path $LegacyWorktree 'VS_Output\Release\temp\plugin_wrapper\plugin_wrapper.res'), (Join-Path $build 'plugin_wrapper.dir\Release\plugin_wrapper.res')),
    @('desktop_starter', (Join-Path $LegacyWorktree 'VS_Output\Release\temp\desktop_starter\ods.res'), (Join-Path $build 'desktop_starter.dir\Release\ods.res')))
  $resResults = foreach ($r in $res) {
    $a = (Get-FileHash $r[1] -Algorithm SHA256).Hash; $b = (Get-FileHash $r[2] -Algorithm SHA256).Hash
    [ordered]@{ project = $r[0]; legacy = $a; cmake = $b; equal = ($a -eq $b) }
  }
  Set-Check 'compiled resources (.res) are byte-identical to legacy' (@($resResults | Where-Object { -not $_.equal }).Count -eq 0) $resResults

  # Command lines
  $replay = Join-Path $ev 'clean-build\msbuild-detailed.log'
  & $msbuild (Join-Path $ev 'clean-build\msbuild.binlog') -noconlog "-flp:v=detailed;logfile=$replay" | Out-Null
  $legacyReplay = Join-Path $legacyEv 'msbuild-detailed.log'
  if (-not (Test-Path $legacyReplay)) { & $msbuild (Join-Path $legacyEv 'msbuild.binlog') -noconlog "-flp:v=detailed;logfile=$legacyReplay" | Out-Null }
  Invoke-Py @((Join-Path $scripts 'cmdlines.py'), '--legacy-root', $LegacyWorktree, '--cmake-build', $build, '--snapshot', $snapshot,
    '--vcpkg-root', $env:VCPKG_ROOT, '--legacy-log', $legacyReplay, '--cmake-log', $replay, '--output', (Join-Path $cmp 'commandlines.json'))
  Invoke-Py @((Join-Path $scripts 'link_order.py'), '--a', "legacy=$legacyReplay", '--b', "cmake=$replay", '--marker', 'opera.res', '--output', (Join-Path $cmp 'opera-link-order.json'))
  $cl = Get-Content (Join-Path $cmp 'commandlines.json') -Raw | ConvertFrom-Json -AsHashtable
  $missingCmds = @($cl.details.legacy_only) + @($cl.details.cmake_only)
  Set-Check 'every legacy compile, link, lib, rc, MIDL, Yasm and MASM step has a CMake counterpart' ($missingCmds.Count -eq 0) @{ unmatched = $missingCmds; summary = $cl.summary }

  # 4. Unchanged rebuild
  $watch = @((Join-Path $build 'bin'), (Join-Path $build '*.dir'), $stage, (Join-Path $build 'Release'))
  $before = Get-Mtimes $watch @('*.obj', '*.pch', '*.dll', '*.exe', '*.lib', '*.res', '*')
  $stampBefore = (Get-Item (Join-Path $build 'stage.stamp')).LastWriteTimeUtc
  Invoke-Build -Label 'incremental-noop' -SkipConfigure
  $after = Get-Mtimes $watch @('*.obj', '*.pch', '*.dll', '*.exe', '*.lib', '*.res', '*')
  $changed = @(Compare-Mtimes $before $after | Where-Object { $_ -notmatch '\\[^\\]+\.tlog\\|\.lastbuildstate$|\.recipe$|\.FileListAbsolute\.txt$|\.log$' })
  $stampAfter = (Get-Item (Join-Path $build 'stage.stamp')).LastWriteTimeUtc
  Set-Check 'unchanged build reuses all outputs (no compile, link or restage)' ($changed.Count -eq 0 -and $stampBefore -eq $stampAfter) @{ changed_outputs = $changed; stage_stamp_unchanged = ($stampBefore -eq $stampAfter) }

  # 5. Deleted generated files are regenerated before compilation
  # A jumbo unit (sourcessetup.py), an included header (generate_hardcoded_searches.py)
  # and a message source compiled by three targets (operasetup.py).
  $gen = @('modules/idle/idle_jumbo.cpp', 'adjunct/desktop_util/search/hardcoded_searches.inl', 'adjunct/m2/src/generated/g_message_m2_mapimessage.cpp')
  foreach ($g in $gen) { Remove-Item (Join-Path $snapshot $g) }
  Invoke-Build -Label 'regen-missing-generated' -SkipConfigure
  $back = @($gen | Where-Object { Test-Path (Join-Path $snapshot $_) })
  $log = Get-Content (Join-Path $ev 'regen-missing-generated\build.log') -Raw
  Set-Check 'deleted generated files are regenerated and the build succeeds' ($back.Count -eq $gen.Count -and $log -match 'generated file\(s\) missing') @{ deleted = $gen; recreated = $back; inventory_unchanged = ((Read-Inventory) -eq $cleanInventory) }

  # 6. Manifest change in the canonical tree, then revert
  $manifest = Join-Path $canonical 'modules\idle\module.sources'
  $original = [IO.File]::ReadAllBytes($manifest)
  $originalTime = (Get-Item $manifest).LastWriteTimeUtc
  try {
    $text = [Text.Encoding]::ASCII.GetString($original)
    $edited = $text -replace 'src/idle_module\.cpp', 'src/idle_module.cpp # [no-jumbo]'
    if ($edited -eq $text) { throw 'manifest edit did not apply' }
    [IO.File]::WriteAllBytes($manifest, [Text.Encoding]::ASCII.GetBytes($edited))
    Invoke-Build -Label 'regen-manifest-change' -SkipConfigure
    $changedInventory = Read-Inventory
    $log = Get-Content (Join-Path $ev 'regen-manifest-change\build.log') -Raw
    $plainUnit = $changedInventory -match '"modules/idle/src/idle_module\.cpp"'
    $snapshotCopy = [IO.File]::ReadAllText((Join-Path $snapshot 'modules\idle\module.sources'))
    $detail = @{ edit = 'modules/idle/module.sources: src/idle_module.cpp # [no-jumbo]';
      reconfigured = ($log -match 'CMake is re-running'); inventory_changed = ($changedInventory -ne $cleanInventory);
      idle_module_compiled_outside_jumbo = $plainUnit; snapshot_has_edit = ($snapshotCopy -match 'no-jumbo') }
  }
  finally {
    [IO.File]::WriteAllBytes($manifest, $original)
    (Get-Item $manifest).LastWriteTimeUtc = $originalTime
  }
  # The restored manifest keeps its original timestamp (so the checkout is
  # byte- and time-identical); the configure step below syncs it by size and
  # timestamp, regardless of whether it looks newer.
  Set-Check 'manifest change reconfigures, regenerates and changes the inventory' `
    ($detail.reconfigured -and $detail.inventory_changed -and $detail.idle_module_compiled_outside_jumbo -and $detail.snapshot_has_edit) $detail
  Invoke-Build -Label 'regen-manifest-revert'
  $revertInventory = Read-Inventory
  Set-Check 'reverting the manifest restores the original inventory' ($revertInventory -eq $cleanInventory) @{ }

  # 7. Canonical fingerprint after
  & python (Join-Path $scripts 'fingerprint.py') take --root $canonical --output (Join-Path $ev 'canonical-after.json')
  & python (Join-Path $scripts 'fingerprint.py') diff --before (Join-Path $ev 'canonical-before.json') --after (Join-Path $ev 'canonical-after.json') --output (Join-Path $ev 'canonical-untouched.json')
  $fp = Get-Content (Join-Path $ev 'canonical-untouched.json') -Raw | ConvertFrom-Json
  Set-Check 'canonical sources untouched by the builds' $fp.untouched @{ files = $fp.files; added = $fp.added; removed = $fp.removed; changed = $fp.changed }

  } # -not CompareOnly
  $cmakeCopy = Join-Path $ev 'cmake\stage'
  # 8. Comparison with the legacy reference
  Invoke-Py @((Join-Path $scripts 'compare.py'), 'inventory', '--tree', (Join-Path $legacyEv 'stage'), '--output', (Join-Path $cmp 'inventory-legacy.json'), '--sevenzip', $sevenZip)
  Invoke-Py @((Join-Path $scripts 'compare.py'), 'diff', '--a', "legacy=$(Join-Path $cmp 'inventory-legacy.json')", '--b', "cmake=$(Join-Path $cmp 'inventory-cmake.json')", '--output', (Join-Path $cmp 'legacy-vs-cmake.json'))
  $d = Get-Content (Join-Path $cmp 'legacy-vs-cmake.json') -Raw | ConvertFrom-Json -AsHashtable
  $peDiff = @($d.differences.GetEnumerator() | Where-Object { $_.Value.status -like 'pe*' })
  $interfacesOk = @($peDiff | Where-Object { $_.Value.status -eq 'pe-interface-different' }).Count -eq 0
  $unexplained = @($d.differences.GetEnumerator() | Where-Object { $_.Value.status -eq 'different' } | ForEach-Object Key)
  Set-Check 'staged paths match legacy' $d.paths_equal @{ files = $d.files; only_legacy = $d.only_in_legacy; only_cmake = $d.only_in_cmake }
  $sizeDiffs = [ordered]@{}
  foreach ($e in $d.differences.GetEnumerator()) { if ($e.Value.size[0] -ne $e.Value.size[1]) { $sizeDiffs[$e.Key] = $e.Value.size } }
  Set-Check 'PE machine types, imports and named exports match legacy' $interfacesOk @{ status_counts = $d.status_counts; pe_machines = $d.pe_machines }
  Set-Check 'no unexplained content differences (lng timestamps, ZIP metadata and PE builds only)' ($unexplained.Count -eq 0) @{ unexplained = $unexplained; status_counts = $d.status_counts }

  # Diagnostic baseline from samepath_legacy.ps1, when present: the legacy build
  # compiled from the same absolute path as the CMake snapshot.
  $samePath = Join-Path $ev 'legacy-samepath\stage'
  if (Test-Path $samePath) {
    Invoke-Py @((Join-Path $scripts 'compare.py'), 'inventory', '--tree', $samePath, '--output', (Join-Path $cmp 'inventory-legacy-samepath.json'), '--sevenzip', $sevenZip)
    Invoke-Py @((Join-Path $scripts 'compare.py'), 'diff', '--a', "samepath=$(Join-Path $cmp 'inventory-legacy-samepath.json')", '--b', "cmake=$(Join-Path $cmp 'inventory-cmake.json')", '--output', (Join-Path $cmp 'legacy-samepath-vs-cmake.json'))
    Invoke-Py @((Join-Path $scripts 'compare.py'), 'diff', '--a', "legacy=$(Join-Path $cmp 'inventory-legacy.json')", '--b', "samepath=$(Join-Path $cmp 'inventory-legacy-samepath.json')", '--output', (Join-Path $cmp 'legacy-vs-legacy-samepath.json'))
    $peBytes = [ordered]@{}
    foreach ($f in 'Opera.dll', 'opera.exe', 'mapi/OperaMAPI.dll', 'pluginwrapper/opera_plugin_wrapper.exe', 'updatechecker/opera_autoupdate.exe') {
      $out = Join-Path $cmp ("pe-bytes-samepath-vs-cmake-" + ($f -replace '[/\\]', '_') + '.json')
      Invoke-Py @((Join-Path $scripts 'pe_bytes.py'), '--a', (Join-Path $samePath $f), '--b', (Join-Path $cmakeCopy $f), '--output', $out) | Out-Null
      $r = Get-Content $out -Raw | ConvertFrom-Json -AsHashtable
      $peBytes[$f] = $r.sections['.text']
    }
    $sp = Get-Content (Join-Path $cmp 'legacy-samepath-vs-cmake.json') -Raw | ConvertFrom-Json -AsHashtable
    $ll = Get-Content (Join-Path $cmp 'legacy-vs-legacy-samepath.json') -Raw | ConvertFrom-Json -AsHashtable
    Set-Check 'per-file sizes match the legacy build compiled from the same source path' ($sp.paths_equal -and $sp.same_size_files -eq $sp.files.samepath) @{ same_size = $sp.same_size_files; files = $sp.files; bytes = $sp.bytes }
    # Against the reference at C:\pw\leg, CMake must differ exactly as legacy
    # MSBuild differs from itself when built at the CMake source path.
    $legacyShift = [ordered]@{}
    foreach ($e in $ll.differences.GetEnumerator()) { if ($e.Value.size[0] -ne $e.Value.size[1]) { $legacyShift[$e.Key] = $e.Value.size } }
    $sameShift = ($sizeDiffs.Count -eq $legacyShift.Count) -and (@($sizeDiffs.Keys | Where-Object { -not $legacyShift.Contains($_) -or "$($legacyShift[$_])" -ne "$($sizeDiffs[$_])" }).Count -eq 0)
    Set-Check 'size differences from the C:\pw\leg reference equal those of legacy rebuilt at the CMake source path' $sameShift @{ cmake_vs_reference = $sizeDiffs; legacy_samepath_vs_reference = $legacyShift }
    $sectionOk = $true
    foreach ($e in $sp.differences.GetEnumerator()) {
      if (-not $e.Value.pe) { continue }
      foreach ($sec in $e.Value.pe.sections.GetEnumerator()) {
        if ($sec.Value -isnot [System.Collections.IDictionary]) { $sectionOk = $false; continue }
        $delta = [math]::Abs([int64]$sec.Value.virtual_size_delta)
        if (($sec.Key -ne '.rdata' -and $delta -ne 0) -or ($sec.Key -eq '.rdata' -and $delta -gt 16)) { $sectionOk = $false }
      }
    }
    $textOk = @($peBytes.Values | Where-Object { -not $_.comparable -or $_.longest_run -gt 4 }).Count -eq 0
    Set-Check 'same-path legacy build: equal section sizes except the PDB-path record, .text differs only in displacement bytes' `
      ($sectionOk -and $textOk) @{ status_counts = $sp.status_counts; text = $peBytes }
  }
  else {
    Set-Check 'per-file sizes match legacy' ($sizeDiffs.Count -eq 0) @{ size_differences = $sizeDiffs }
  }

  # 9. Smoke test of both staged products
  Invoke-Py @((Join-Path $scripts 'smoke.py'), '--work', (Join-Path $ev 'smoke'), '--output', (Join-Path $ev 'smoke\smoke.json'),
    '--product', "legacy=$(Join-Path $legacyEv 'stage')", '--product', "cmake=$cmakeCopy")
  $smoke = Get-Content (Join-Path $ev 'smoke\smoke.json') -Raw | ConvertFrom-Json
  Set-Check 'loopback HTML, JavaScript and layout smoke test passes for legacy and CMake' (@($smoke | Where-Object { -not $_.passed }).Count -eq 0) @($smoke | ForEach-Object { @{ product = $_.product; passed = $_.passed; title = ($_.window_titles -join ' | '); exit = $_.exit_code } })
}
finally { Pop-Location }

$failed = @($checks.GetEnumerator() | Where-Object { -not $_.Value.pass } | ForEach-Object Key)
Write-Host "`n$($checks.Count - $failed.Count)/$($checks.Count) checks passed"
if ($failed.Count) { $failed | ForEach-Object { Write-Host "FAILED: $_" }; exit 1 }
