# Penyiapan Xena saat pertama dipakai: unduh pemasang resmi (uv), Python khusus Xena, dan pustaka inti.
# Semuanya masuk ke -Runtime; Python lain di komputer tidak disentuh. Aman diulang kalau terputus.
param(
    [Parameter(Mandatory)][string]$Runtime
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # tanpa ini unduhan PowerShell 5.1 sangat lambat
[Console]::OutputEncoding = [Text.Encoding]::UTF8
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$UvVersion = '0.13.15'
$UvSha256 = 'acd56d3aa1f34368c52f7f5d3230abdf3e17f43247c396c0096821f5219b5c6c'
$UvUrl = "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-x86_64-pc-windows-msvc.zip"
$PythonVersion = '3.11'

function Step($n, $text) { Write-Output "STEP|$n|4|$text" }
function Fail($text) { Write-Output "ERROR|$text"; exit 1 }

# Perintah luar menulis progres ke stderr; itu bukan galat. Yang dinilai kode keluarnya.
function Invoke-Uv {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & $uv @args 2>&1 | ForEach-Object { "$_" } | Write-Output
    $ErrorActionPreference = $old
    if ($LASTEXITCODE -ne 0) { Fail 'Unduhan komponen gagal. Periksa internet lalu coba lagi.' }
}

try {
    New-Item -ItemType Directory -Force -Path $Runtime | Out-Null
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $Runtime 'python'
    $env:UV_CACHE_DIR = Join-Path $Runtime 'cache'
    $env:UV_PYTHON_PREFERENCE = 'only-managed'
    $env:UV_NO_PROGRESS = '1'
    $env:UV_NO_CONFIG = '1'
    $lock = Join-Path $PSScriptRoot 'requirements-core.lock'
    $ready = Join-Path $Runtime 'ready.txt'
    $venv = Join-Path $Runtime 'venv'
    $uv = Join-Path $Runtime 'uv.exe'

    Step 1 'Mengunduh pemasang'
    if (-not (Test-Path $uv)) {
        $zip = Join-Path $Runtime 'uv.zip'
        try { Invoke-WebRequest -UseBasicParsing -Uri $UvUrl -OutFile $zip } catch { Fail 'Pemasang tidak bisa diunduh. Periksa internet lalu coba lagi.' }
        if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $UvSha256) {
            Remove-Item $zip -Force
            Fail 'Sidik jari pemasang tidak cocok, jadi tidak dijalankan.'
        }
        Expand-Archive -Path $zip -DestinationPath $Runtime -Force
        Remove-Item $zip -Force
    }

    Step 2 'Menyiapkan Python khusus Xena'
    if (Test-Path $ready) { Remove-Item $ready -Force }
    if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
        Invoke-Uv venv $venv --python $PythonVersion --clear
    }

    Step 3 'Mengunduh komponen inti'
    Invoke-Uv pip install --python (Join-Path $venv 'Scripts\python.exe') -r $lock

    Step 4 'Selesai'
    Copy-Item $lock $ready -Force   # notch membandingkan isinya: daftar berubah = siapkan ulang
}
catch {
    Fail "Penyiapan gagal: $($_.Exception.Message)"
}
