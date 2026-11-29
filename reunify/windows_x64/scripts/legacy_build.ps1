<#
.SYNOPSIS
  Build the legacy MSBuild Windows x64 Release product in a clean worktree and
  collect its staged tree and logs as the Stage 1 comparison reference.

.DESCRIPTION
  Runs the exact command sequence of .github/workflows/windows-x64.yml from the
  root of a clean worktree, with MSBuild binary logging enabled. The staged
  Release/ tree is copied into <Evidence>/legacy/stage so the comparison uses a
  copy that lives next to the CMake candidate evidence.
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory)] [string] $Worktree,
  [Parameter(Mandatory)] [string] $Evidence,
  [string] $VcpkgRoot = $env:VCPKG_ROOT,
  [string] $SevenZipDir = $env:PRESTO_7Z_DIR,
  [string] $PerlRoot = 'C:\Strawberry',
  [int] $MaxCpu = 0,
  [string] $Name = 'legacy'
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'toolenv.ps1')

Assert-PrestoName $Name 'Name'
$Worktree = (Resolve-Path $Worktree).Path
$out = Join-Path $Evidence $Name
New-Item -ItemType Directory -Force $out | Out-Null
Use-PrestoToolEnv -VcpkgRoot $VcpkgRoot -SevenZipDir $SevenZipDir -PerlRoot $PerlRoot
$VcpkgRoot = $env:PRESTO_VCPKG_ROOT

$commands = [System.Collections.Generic.List[string]]::new()
function Invoke-Logged([string] $Name, [string] $Exe, [string[]] $Arguments, [int[]] $Ok = @(0)) {
  $log = Join-Path $out "$Name.log"
  $line = "$Exe " + ($Arguments -join ' ')
  $commands.Add("[$Name] (cwd $Worktree) $line")
  $sw = [Diagnostics.Stopwatch]::StartNew()
  & $Exe @Arguments *> $log
  $rc = $LASTEXITCODE
  $commands.Add("[$Name] exit $rc in $([int]$sw.Elapsed.TotalSeconds)s")
  if ($Ok -notcontains $rc) { throw "$Name failed with exit code $rc (see $log)" }
}

Push-Location $Worktree
try {
  $head = git -c "safe.directory=$($Worktree -replace '\\','/')" rev-parse HEAD
  Invoke-Logged operasetup python @('modules/hardcore/scripts/operasetup.py', '-DMSWIN=1', '-DFEATURE_SELFTEST=NO', '-DSYSTEM_64BIT=YES',
    '--platform_product_config=platforms/windows/config.h', '--makelang_db=data/strings/english.db',
    '--makelang_db=adjunct/quick/english_local.db', '--makelang_opt=-E', '--mainline_configuration=current', '-I.', '--generate_pch')
  Invoke-Logged hardcoded-search python @('adjunct/desktop_util/search/generate_hardcoded_searches.py')
  foreach ($f in 'core\pch.h', 'adjunct\desktop_util\search\hardcoded_searches.inl') {
    if (-not (Test-Path $f)) { throw "$f was not generated" }
  }
  Invoke-Logged sourcessetup python @('modules/hardcore/scripts/sourcessetup.py', '--ignore-missing-sources') -Ok 0, 2
  Invoke-Logged vcxproj-update python @('platforms/windows/vcxproj_update.py')

  $msbuild = Find-PrestoMSBuild
  $m = if ($MaxCpu -gt 0) { "-m:$MaxCpu" } else { '-m' }
  Invoke-Logged msbuild $msbuild @('platforms\windows\Opera_vc2010.sln', '-t:Build', '-p:Configuration=Release', '-p:Platform=x64',
    "-p:VcpkgRoot=$VcpkgRoot", $m, '-nologo', '-v:minimal', "-bl:$(Join-Path $out 'msbuild.binlog')")
}
finally { Pop-Location }

$stage = Join-Path $out 'stage'
Remove-PrestoTree $stage $Evidence
Copy-Item -Recurse (Join-Path $Worktree 'Release') $stage
$commands | Set-Content (Join-Path $out 'commands.txt')
[ordered]@{
  worktree = $Worktree; head = $head; msbuild = $msbuild; vcpkg_root = $VcpkgRoot
  toolchain = Get-PrestoToolVersions
} | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $out 'build-info.json')
Write-Host "legacy stage copied to $stage"
