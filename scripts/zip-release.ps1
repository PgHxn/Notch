param([switch]$Full)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$target = if ($env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR } else { Join-Path $root 'src-tauri\target' }
$rel  = Join-Path $target 'release'

if ($Full) { $zipName = 'Windows-Island-Full.zip' } else { $zipName = 'Windows-Island.zip' }
$zip = Join-Path $root $zipName

$files = @(
    (Join-Path $rel 'windows-island.exe'),
    (Join-Path $rel 'WebView2Loader.dll')
)
foreach ($f in $files) {
    if (-not (Test-Path $f)) { throw "File tidak ada: $f" }
}

# Build Full: sertakan kode server Xena (folder xena-core). Python dan pustakanya diunduh di komputer pemakai.
if ($Full) {
    $stage = Join-Path $target 'xena-stage'
    if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
    $core = Join-Path $stage 'xena-core'
    # Hanya kode dan daftar paket: tanpa .venv, tes, cache, atau data pengguna.
    foreach ($part in 'app', 'packaging') {
        $source = Join-Path $root "xena-ai\$part"
        Get-ChildItem $source -Recurse -File |
            Where-Object { $_.Extension -in '.py', '.ps1', '.lock' -and $_.Name -ne 'make_locks.py' -and $_.FullName -notmatch '__pycache__' } |
            ForEach-Object {
                $dest = Join-Path (Join-Path $core $part) $_.FullName.Substring($source.Length + 1)
                New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
                Copy-Item $_.FullName $dest
            }
    }
    $files += $core
}

if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path $files -DestinationPath $zip
Write-Host ("Zip dibuat: {0} ({1:N1} MB)" -f $zip, ((Get-Item $zip).Length / 1MB))
