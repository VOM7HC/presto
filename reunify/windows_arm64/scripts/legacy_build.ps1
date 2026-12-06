<#
.SYNOPSIS
  Build the legacy MSBuild Windows ARM64 Release product in a clean worktree and
  collect its staged tree and logs as the Stage 1 comparison reference.

.DESCRIPTION
  Runs the command sequence of .github/workflows/windows-arm64.yml from the root
  of a clean worktree on a native Windows ARM64 host, with the native ARM64
  MSBuild and an MSBuild binary log. The staged Release/ tree is copied into
  <Evidence>/<Name>/stage so the comparison uses a copy that lives next to the
  CMake candidate evidence. The build records (tlogs, .res, maps) stay in the
  worktree for cmdlines.py and verify.ps1.

.EXAMPLE
  powershell -File reunify/windows_arm64/scripts/legacy_build.ps1 -Worktree C:\pw\a64\leg `
    -Evidence reunify/windows_arm64/out/release/evidence -VcpkgRoot C:\dev\vcpkg -SevenZipDir 'C:\Program Files\7-Zip'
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
$arch = Assert-PrestoNativeArm64
$Worktree = (Resolve-Path $Worktree).Path
New-Item -ItemType Directory -Force $Evidence | Out-Null
$Evidence = (Resolve-Path $Evidence).Path
$out = Join-Path $Evidence $Name
New-Item -ItemType Directory -Force $out | Out-Null
Use-PrestoToolEnv -VcpkgRoot $VcpkgRoot -SevenZipDir $SevenZipDir -PerlRoot $PerlRoot
$VcpkgRoot = $env:PRESTO_VCPKG_ROOT

$commands = New-Object System.Collections.Generic.List[string]
function Invoke-Logged([string] $Step, [string] $Exe, [string[]] $Arguments, [int[]] $Ok = @(0)) {
  $log = Join-Path $out "$Step.log"
  $commands.Add("[$Step] (cwd $Worktree) $Exe " + ($Arguments -join ' '))
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $rc = Invoke-PrestoToLog $Exe $Arguments $log
  $commands.Add("[$Step] exit $rc in $([int]$sw.Elapsed.TotalSeconds)s")
  $commands | Set-Content (Join-Path $out 'commands.txt')
  if ($Ok -notcontains $rc) {
    Get-Content $log | Select-String -Pattern 'error' | Select-Object -First 20 | ForEach-Object { Write-Host $_.Line }
    throw "$Step failed with exit code $rc (see $log)"
  }
  Write-Host "$Step ok ($([int]$sw.Elapsed.TotalSeconds)s)"
}

$msbuild = Find-PrestoMSBuild
$started = (Get-Date).ToUniversalTime().ToString('o')
Push-Location $Worktree
try {
  $head = (& git -c "safe.directory=$($Worktree -replace '\\','/')" rev-parse HEAD) -join ''
  $dirty = @(& git -c "safe.directory=$($Worktree -replace '\\','/')" status --porcelain --untracked-files=no)
  if ($dirty.Count) { throw "the legacy worktree has tracked modifications: $($dirty[0])" }
  Invoke-Logged operasetup python @('modules/hardcore/scripts/operasetup.py', '-DMSWIN=1', '-DFEATURE_SELFTEST=NO', '-DSYSTEM_64BIT=YES',
    '--platform_product_config=platforms/windows/config.h', '--makelang_db=data/strings/english.db',
    '--makelang_db=adjunct/quick/english_local.db', '--makelang_opt=-E', '--mainline_configuration=current', '-I.', '--generate_pch')
  Invoke-Logged hardcoded-search python @('adjunct/desktop_util/search/generate_hardcoded_searches.py')
  foreach ($f in 'core\pch.h', 'adjunct\desktop_util\search\hardcoded_searches.inl') {
    if (-not (Test-Path $f)) { throw "$f was not generated" }
  }
  Invoke-Logged sourcessetup python @('modules/hardcore/scripts/sourcessetup.py', '--ignore-missing-sources') -Ok 0, 2
  Invoke-Logged vcxproj-update python @('platforms/windows/vcxproj_update.py')

  $m = if ($MaxCpu -gt 0) { "-m:$MaxCpu" } else { '-m' }
  # windows-arm64.yml: Platform=ARM64 and the global WholeProgramOptimization=true.
  Invoke-Logged msbuild $msbuild @('platforms\windows\Opera_vc2010.sln', '-t:Build', '-p:Configuration=Release', '-p:Platform=ARM64',
    '-p:WholeProgramOptimization=true', "-p:VcpkgRoot=$VcpkgRoot", $m, '-nologo', '-v:minimal', "-bl:$(Join-Path $out 'msbuild.binlog')")
}
finally { Pop-Location }

$stage = Join-Path $out 'stage'
Remove-PrestoTree $stage $Evidence
Copy-Item -Recurse (Join-Path $Worktree 'Release') $stage
[ordered]@{
  worktree = $Worktree; head = $head; started_utc = $started; finished_utc = (Get-Date).ToUniversalTime().ToString('o')
  msbuild = $msbuild; vcpkg_root = $VcpkgRoot; architecture = $arch
  build_processes = Get-PrestoBuildProcessArchitectures
  toolchain = Get-PrestoToolVersions
} | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $out 'build-info.json')
Write-Host "legacy stage copied to $stage"
# Success: report 0 explicitly, whatever exit code the last native tool left.
exit 0
