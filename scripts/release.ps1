# Rilis: notch beserta Xena, hasilnya Windows-Island.zip.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$env:CARGO_TARGET_DIR = Join-Path $root 'src-tauri\target-full'
pnpm tauri build -f xena -c src-tauri/tauri.full.conf.json
if ($LASTEXITCODE -ne 0) { throw 'Build gagal' }
& (Join-Path $PSScriptRoot 'zip-release.ps1')
