# Shared tool discovery for the Windows x64 legacy and CMake builds.
# Dot-source this file; it defines functions only.

function Find-PrestoVsInstall {
  $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
  $path = & $vswhere -latest -version '[18.0,19.0)' -requires Microsoft.Component.MSBuild -property installationPath
  if (-not $path) { throw 'Visual Studio 2026 with MSBuild was not found' }
  return $path
}

function Find-PrestoMSBuild {
  $exe = Join-Path (Find-PrestoVsInstall) 'MSBuild\Current\Bin\amd64\MSBuild.exe'
  if (-not (Test-Path $exe)) { throw "MSBuild.exe not found at $exe" }
  return $exe
}

# Puts Strawberry Perl, Yasm and the 7-Zip CLI ahead of everything else on PATH
# (the packaging step calls `perl` and `7z` by name) and records the vcpkg root.
function Use-PrestoToolEnv([string] $VcpkgRoot, [string] $SevenZipDir, [string] $PerlRoot = 'C:\Strawberry') {
  if (-not $VcpkgRoot) { $VcpkgRoot = $env:VCPKG_INSTALLATION_ROOT }
  if (-not $VcpkgRoot) { throw 'Pass -VcpkgRoot or set VCPKG_ROOT' }
  foreach ($lib in 'libcurl.lib', 'libssl.lib', 'libcrypto.lib', 'libzs.lib') {
    if (-not (Test-Path (Join-Path $VcpkgRoot "installed\x64-windows-static\lib\$lib"))) {
      throw "x64-windows-static $lib is missing under $VcpkgRoot"
    }
  }
  $env:PRESTO_VCPKG_ROOT = (Resolve-Path $VcpkgRoot).Path
  $prepend = @("$PerlRoot\perl\bin", "$PerlRoot\c\bin")
  if ($SevenZipDir) { $prepend = @((Resolve-Path $SevenZipDir).Path) + $prepend }
  $env:PATH = ($prepend -join ';') + ';' + $env:PATH
  $seven = Get-Command 7z.exe -ErrorAction SilentlyContinue
  if (-not $seven) { throw '7z.exe is not on PATH; pass -SevenZipDir (the skin and dictionary ZIPs need it)' }
  & perl -MXML::Twig -e 1
  if ($LASTEXITCODE -ne 0) { throw 'perl with XML::Twig is not first on PATH' }
  if (-not (Get-Command yasm.exe -ErrorAction SilentlyContinue)) { throw 'yasm.exe is not on PATH' }
}

function Get-PrestoToolVersions {
  $vs = Find-PrestoVsInstall
  $vcver = (Get-Content (Join-Path $vs 'VC\Auxiliary\Build\Microsoft.VCToolsVersion.default.txt')).Trim()
  $cl = Join-Path $vs "VC\Tools\MSVC\$vcver\bin\Hostx64\x64\cl.exe"
  $clBanner = (& $cl 2>&1 | Select-Object -First 1) -join ''
  [ordered]@{
    visual_studio = $vs
    msbuild = ((& (Find-PrestoMSBuild) -version -nologo) | Select-Object -Last 1)
    vc_tools = $vcver
    cl = $clBanner.ToString().Trim()
    windows_sdk = (Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\Include' | Sort-Object Name | Select-Object -Last 1).Name
    cmake = ((& cmake --version) | Select-Object -First 1)
    python = ((& python --version 2>&1) -join '')
    perl = ((& perl -e 'print $^V') -join '')
    xml_twig = ((& perl -MXML::Twig -e 'print $XML::Twig::VERSION') -join '')
    yasm = ((& yasm --version) | Select-Object -First 1)
    sevenzip = ((& 7z.exe i 2>&1) | Where-Object { $_ -match '^7-Zip' } | Select-Object -First 1)
    sevenzip_path = (Get-Command 7z.exe).Source
    vcpkg_root = $env:PRESTO_VCPKG_ROOT
    vcpkg_x64_windows_static = @(Get-ChildItem (Join-Path $env:PRESTO_VCPKG_ROOT 'installed\vcpkg\info') -Filter '*_x64-windows-static.list' |
        ForEach-Object { $_.BaseName -replace '_x64-windows-static$', '' })
  }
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
# sharing errors (antivirus or indexer scans right after a build).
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
