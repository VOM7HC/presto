# Packages the standard skin into Release\skin\standard_skin.zip.
# Opera loads its default skin from this archive; without it the UI renders broken
# (black toolbar, missing icons). The build does not create it, so run this after building.
param([string]$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path)

$src = Join-Path $Repo 'adjunct\resources\skin\standard_skin'
$dstDir = Join-Path $Repo 'Release\skin'
$dst = Join-Path $dstDir 'standard_skin.zip'

if (-not (Test-Path (Join-Path $src 'skin.ini'))) { throw "skin.ini not found in $src" }

New-Item -ItemType Directory -Force $dstDir | Out-Null
if (Test-Path $dst) { Remove-Item $dst -Force }
Compress-Archive -Path (Join-Path $src '*') -DestinationPath $dst -CompressionLevel Optimal -Force
Write-Output "wrote $dst"
