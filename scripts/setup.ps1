<#
.SYNOPSIS
  One-time native Windows setup for CodeMind AI (no Docker).
  - creates backend\.venv (Python 3.12) and installs pinned backend dependencies
  - installs frontend npm dependencies
  - downloads the official Qdrant Windows binary into tools\qdrant (if missing)
  - creates .env from .env.example (if missing) with a generated APP_SECRET_KEY
  - applies database migrations and builds the demo repository + benchmark
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "== Python virtual environment" -ForegroundColor Cyan
if (-not (Test-Path "backend\.venv\Scripts\python.exe")) { py -3.12 -m venv backend\.venv }
& backend\.venv\Scripts\python.exe -m pip install --upgrade pip
& backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.lock.txt

Write-Host "== Frontend dependencies" -ForegroundColor Cyan
Push-Location frontend; npm ci; Pop-Location

Write-Host "== Qdrant (native binary)" -ForegroundColor Cyan
if (-not (Test-Path "tools\qdrant\qdrant.exe")) {
  New-Item -ItemType Directory -Force tools\qdrant | Out-Null
  $ver = "v1.20.3"
  $zip = "tools\qdrant\qdrant.zip"
  Invoke-WebRequest "https://github.com/qdrant/qdrant/releases/download/$ver/qdrant-x86_64-pc-windows-msvc.zip" -OutFile $zip -UseBasicParsing
  Expand-Archive $zip -DestinationPath tools\qdrant -Force; Remove-Item $zip
}
& tools\qdrant\qdrant.exe --version

Write-Host "== Configuration" -ForegroundColor Cyan
if (-not (Test-Path ".env")) {
  $bytes = New-Object byte[] 48; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  $secret = [Convert]::ToBase64String($bytes).Replace('+','-').Replace('/','_').TrimEnd('=')
  (Get-Content .env.example) -replace '^APP_SECRET_KEY=$', "APP_SECRET_KEY=$secret" | Set-Content -Encoding utf8 .env
  Write-Host "Created .env - set NVIDIA_API_KEY in it before starting." -ForegroundColor Yellow
}

Write-Host "== Database migrations + demo data" -ForegroundColor Cyan
Push-Location backend; & .venv\Scripts\python.exe -c "from app.database.migrate import upgrade_to_head; upgrade_to_head()"; Pop-Location
& backend\.venv\Scripts\python.exe scripts\build_demo_repo.py
& backend\.venv\Scripts\python.exe scripts\build_benchmark.py
Write-Host "Setup complete. Start everything with: powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1" -ForegroundColor Green
