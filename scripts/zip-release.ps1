param([switch]$Full)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$rel  = Join-Path $root 'src-tauri\target\release'

if ($Full) { $zipName = 'Windows-Island-Full.zip' } else { $zipName = 'Windows-Island.zip' }
$zip = Join-Path $root $zipName

$files = @(
    (Join-Path $rel 'windows-island.exe'),
    (Join-Path $rel 'WebView2Loader.dll')
)
foreach ($f in $files) {
    if (-not (Test-Path $f)) { throw "File tidak ada: $f" }
}

# Build Full: sertakan sidecar Xena bila sudah ada (dibuat di Step 9).
if ($Full) {
    $sidecar = Join-Path $rel 'xena-core.exe'
    if (Test-Path $sidecar) { $files += $sidecar }
    else { Write-Warning "xena-core.exe belum ada, zip Full dibuat tanpa sidecar." }
}

if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path $files -DestinationPath $zip
Write-Host "Zip dibuat: $zip"
