<#
.SYNOPSIS
  Park Studio Lite — Windows 一键安装与启动脚本（云 SaaS + 本地 FFmpeg 剪辑 + 手机扫码带走）
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\scripts\install-lite.ps1 -CloudApiUrl "https://api.example.com" -PartnerCode "PARTNER1"
#>
param(
  [string]$BrandName = "Park Studio Lite",
  [string]$CloudApiUrl = "",
  [string]$PartnerCode = "PARK",
  [int]$Port = 8792
)

$ErrorActionPreference = "Stop"
Write-Host "==> 正在准备 $BrandName（Windows 本地剪辑客户端）..." -ForegroundColor Cyan

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
  Write-Host "  正在通过 winget 安装 FFmpeg（仅用于本机极速剪辑，原片不上传云端）..." -ForegroundColor Yellow
  winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
}

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
  Write-Host "  正在通过 winget 安装 Python 3.12..." -ForegroundColor Yellow
  winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements
}

$DataDir = Join-Path $env:USERPROFILE ".park-studio"
$VenvDir = Join-Path $DataDir "venv-lite"
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null

if (-not (Test-Path (Join-Path $VenvDir "Scripts\python.exe"))) {
  python -m venv $VenvDir
}

$Py = Join-Path $VenvDir "Scripts\python.exe"
& $Py -m pip install --upgrade pip -q
& $Py -m pip install fastapi uvicorn pyyaml httpx websockets python-multipart qrcode pillow -q

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
& $Py -m pip install -e $RepoRoot -q

$CfgPath = Join-Path $DataDir "config.yaml"
if (-not (Test-Path $CfgPath)) {
@"
uiMode: lite
brandName: "$BrandName"
cloudApiUrl: "$CloudApiUrl"
partnerCode: "$PartnerCode"
"@ | Set-Content -Path $CfgPath -Encoding UTF8
}

Write-Host "✓ 安装完成！正在启动本机剪辑引擎（http://127.0.0.1:$Port/lite）..." -ForegroundColor Green
Start-Process "http://127.0.0.1:$Port/lite"
& $Py -m park_studio.server serve --host 0.0.0.0 --port $Port
