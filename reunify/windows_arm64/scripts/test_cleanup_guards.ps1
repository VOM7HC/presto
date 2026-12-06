<#
.SYNOPSIS
  Regression test for the recursive-cleanup guards in build.ps1, toolenv.ps1,
  smoke.py and presto_setup.py, run against a disposable fixture.

.EXAMPLE
  powershell -File reunify/windows_arm64/scripts/test_cleanup_guards.ps1 [-Output result.json]
#>
[CmdletBinding()]
param([string] $Output = '')
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'toolenv.ps1')

$fx = Join-Path ([IO.Path]::GetTempPath()) ("presto-cleanup-guards-" + [guid]::NewGuid().ToString('N').Substring(0, 8))
$port = Join-Path $fx 'port'
$ws = Join-Path $port 'out\release'
$victim = Join-Path $fx 'victim'
$sentinel = Join-Path $victim 'sentinel.txt'
New-Item -ItemType Directory -Force (Join-Path $port 'scripts'), $victim | Out-Null
Copy-Item (Join-Path $PSScriptRoot '*') (Join-Path $port 'scripts') -Recurse
'keep' | Set-Content $sentinel
foreach ($d in 'source', 'build', 'stage', 'evidence\old') {
  New-Item -ItemType Directory -Force (Join-Path $ws $d) | Out-Null
  'x' | Set-Content (Join-Path $ws "$d\file.txt")
}
$stub = Join-Path $fx 'cmake.cmd'
"@echo off`r`nif ""%1""==""--version"" echo cmake version 4.3.4`r`nexit /b 0" | Set-Content $stub -Encoding ascii

$results = New-Object System.Collections.Generic.List[object]
function Test-Case([string] $Name, [bool] $Pass, [string] $Detail = '') {
  $ok = $Pass -and (Test-Path -LiteralPath $sentinel)
  $results.Add([ordered]@{ case = $Name; pass = $ok; detail = $Detail })
  Write-Host ("[{0}] {1} {2}" -f ($(if ($ok) { 'PASS' } else { 'FAIL' }), $Name, $Detail))
}
function Invoke-Rejected([scriptblock] $Block) {
  try { & $Block; return @($false, 'no error') } catch { return @($true, $_.Exception.Message) }
}
# Windows PowerShell 5.1 turns native stderr into error records when it is
# redirected; collect it as text instead of stopping on it.
function Invoke-Merged([string] $Exe, [string[]] $Arguments) {
  $ErrorActionPreference = 'Continue'
  $o = & $Exe @Arguments 2>&1 | ForEach-Object { "$_" } | Out-String
  return $o
}
function Invoke-Build([string[]] $Arguments) {
  $ErrorActionPreference = 'Continue'
  $log = & (Get-PrestoShell) -NoProfile -ExecutionPolicy Bypass -File (Join-Path $port 'scripts\build.ps1') @Arguments -CMake $stub 2>&1 | ForEach-Object { "$_" } | Out-String
  return @($LASTEXITCODE, $log.Trim())
}

try {
  foreach ($bad in '..', '..\victim', '../victim', 'C:\victim', '\victim', '\\server\share', 'a\b', '.', 'a.', 'CON', 'nul.txt', '', ('x' * 65), "abc`n") {
    $r = Invoke-Rejected { Assert-PrestoName $bad 'Label' }
    Test-Case "name rejected: '$bad'" $r[0] $r[1]
  }
  foreach ($good in 'cmake', 'ci', 'clean-build', 'legacy-samepath', 'regen-manifest-revert', 'incremental-noop', 'v1.2_x') {
    $r = Invoke-Rejected { Assert-PrestoName $good 'Label' }
    Test-Case "name accepted: '$good'" (-not $r[0]) $r[1]
  }

  $r = Invoke-Rejected { Remove-PrestoTree $victim $ws }
  Test-Case 'tree outside root rejected' $r[0] $r[1]
  $r = Invoke-Rejected { Remove-PrestoTree "$ws\..\..\..\victim" $ws }
  Test-Case 'dot-dot path resolves to the victim' ([IO.Path]::GetFullPath("$ws\..\..\..\victim") -eq $victim)
  Test-Case 'dot-dot escape rejected' $r[0] $r[1]
  $r = Invoke-Rejected { Remove-PrestoTree $ws $ws }
  Test-Case 'root itself rejected' $r[0] $r[1]

  New-Item -ItemType Junction -Path (Join-Path $ws 'evidence\jlabel') -Target $victim | Out-Null
  $r = Invoke-Rejected { Remove-PrestoTree (Join-Path $ws 'evidence\jlabel') $ws }
  Test-Case 'junction target rejected' $r[0] $r[1]
  $r = Invoke-Rejected { Remove-PrestoTree (Join-Path $ws 'evidence\jlabel\sub') $ws }
  Test-Case 'junction ancestor rejected' $r[0] $r[1]

  $inner = Join-Path $ws 'evidence\inner'
  New-Item -ItemType Directory -Force $inner | Out-Null
  New-Item -ItemType Junction -Path (Join-Path $inner 'link') -Target $victim | Out-Null
  Remove-PrestoTree $inner $ws
  Test-Case 'junction inside a removed tree is unlinked, not followed' (-not (Test-Path $inner)) "sentinel kept: $(Test-Path $sentinel)"

  foreach ($bad in '..\..\..\..\victim', $victim, '..', 'jlabel') {
    $b = Invoke-Build @('-Label', $bad, '-Clean')
    $intact = (Test-Path (Join-Path $ws 'source\file.txt')) -and (Test-Path (Join-Path $ws 'stage\file.txt'))
    Test-Case "build.ps1 -Clean -Label '$bad' fails before cleanup" ($b[0] -ne 0 -and $intact) (($b[1] -split "`n" | Select-String 'refusing|must be' | Select-Object -First 1) -as [string])
  }

  $b = Invoke-Build @('-Label', 'clean-build', '-Clean')
  $cleaned = -not (Test-Path (Join-Path $ws 'source')) -and (Test-Path (Join-Path $ws 'evidence\clean-build\commands.txt')) -and
    (Test-Path (Join-Path $ws 'evidence\old\file.txt'))
  Test-Case "build.ps1 -Clean -Label 'clean-build' works" ($b[0] -eq 0 -and $cleaned) "exit $($b[0])"
  $b = Invoke-Build @('-Label', 'cmake', '-SkipConfigure')
  Test-Case "build.ps1 -Label 'cmake' works" ($b[0] -eq 0 -and (Test-Path (Join-Path $ws 'evidence\cmake\commands.txt'))) "exit $($b[0])"

  $smokeWork = Join-Path $fx 'smoke'
  New-Item -ItemType Directory -Force $smokeWork | Out-Null
  New-Item -ItemType Junction -Path (Join-Path $smokeWork 'jprod') -Target $victim | Out-Null
  foreach ($bad in '..', '..\victim', $victim, 'jprod') {
    $o = Invoke-Merged python @('-I', (Join-Path $port 'scripts\smoke.py'), '--work', $smokeWork, '--output', (Join-Path $fx 'smoke.json'), '--product', "$bad=$victim")
    Test-Case "smoke.py rejects product label '$bad'" ($LASTEXITCODE -ne 0 -and $o -match 'label must be|refusing') $o.Trim()
  }
  $o = Invoke-Merged python @('-I', (Join-Path $port 'scripts\smoke.py'), '--work', (Join-Path $smokeWork 'jprod'), '--output', (Join-Path $fx 'smoke.json'), '--product', "legacy=$victim")
  Test-Case 'smoke.py rejects a --work junction' ($LASTEXITCODE -ne 0 -and $o -match 'refusing') $o.Trim()

  $snap = Join-Path $fx 'snapshot'
  New-Item -ItemType Directory -Force (Join-Path $snap 'tracked') | Out-Null
  'x' | Set-Content (Join-Path $snap 'tracked\keep.txt')
  'x' | Set-Content (Join-Path $snap 'tracked\stray.txt')
  New-Item -ItemType Junction -Path (Join-Path $snap 'tracked\link') -Target $victim | Out-Null
  $code = "import sys; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); import presto_setup as p; p.purge_untracked(sys.argv[2], {'tracked/keep.txt'})"
  & python -I -c $code (Join-Path $port 'scripts') $snap | Out-Null
  Test-Case 'snapshot purge does not follow junctions' ($LASTEXITCODE -eq 0 -and -not (Test-Path (Join-Path $snap 'tracked\stray.txt')) -and
    (Test-Path (Join-Path $snap 'tracked\keep.txt'))) "sentinel kept: $(Test-Path $sentinel)"
}
finally {
  Get-ChildItem $fx -Recurse -Force -Attributes ReparsePoint -ErrorAction SilentlyContinue | ForEach-Object { [IO.Directory]::Delete($_.FullName) }
  [IO.Directory]::Delete($fx, $true)
}

$failed = @($results | Where-Object { -not $_.pass })
if ($Output) { $results | ConvertTo-Json -Depth 3 | Set-Content $Output }
Write-Host "$($results.Count - $failed.Count)/$($results.Count) cleanup guard cases passed"
if ($failed) { exit 1 }
