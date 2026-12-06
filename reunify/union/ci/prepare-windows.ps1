$ErrorActionPreference = 'Stop'
$arch = $env:PRESTO_TARGET.Split('_')[1]
. "$env:GITHUB_WORKSPACE/reunify/$env:PRESTO_TARGET/scripts/toolenv.ps1"
if ($arch -eq 'arm64') {
    Assert-PrestoNativeArm64 | ConvertTo-Json
    choco install strawberryperl 7zip -y --no-progress
} else {
    choco install strawberryperl 7zip yasm -y --no-progress
}
if ($LASTEXITCODE) { throw 'Chocolatey dependency setup failed' }
$seven = Join-Path $env:ProgramFiles '7-Zip'
$perl = 'C:\Strawberry\perl\bin'
$perlTools = 'C:\Strawberry\c\bin'
$env:PATH = "$seven;$perl;$perlTools;$env:PATH"
cpanm --notest XML::Twig
if ($LASTEXITCODE) { throw 'XML::Twig setup failed' }
python -m pip install --upgrade 'cmake>=4.2,<5'
if ($LASTEXITCODE) { throw 'CMake setup failed' }
$cmake = python -c "import cmake,os; print(os.path.join(cmake.CMAKE_BIN_DIR,'cmake.exe'))"
if ($LASTEXITCODE) { throw 'CMake lookup failed' }
$vcpkgRoot = $env:VCPKG_INSTALLATION_ROOT
& "$vcpkgRoot\vcpkg.exe" install --triplet "$arch-windows-static" 'curl[ssl]' openssl zlib
if ($LASTEXITCODE) { throw 'vcpkg install failed' }
@($seven, $perl, $perlTools) | Out-File -FilePath $env:GITHUB_PATH -Encoding utf8 -Append
@("PRESTO_CMAKE=$cmake", "VCPKG_ROOT=$vcpkgRoot", "PRESTO_7Z_DIR=$seven") |
    Out-File -FilePath $env:GITHUB_ENV -Encoding utf8 -Append
