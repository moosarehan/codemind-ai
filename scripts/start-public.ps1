<#
  CodeMind AI - put the running app on the internet through a free Cloudflare quick tunnel.

  Prerequisites (once):
    1. tools\cloudflared\cloudflared.exe   (official build from github.com/cloudflare/cloudflared/releases)
    2. In .env:                REGISTRATION_INVITE_CODE=<some code>   (so strangers cannot sign up)
    3. In frontend\.env.production.local:  CODEMIND_SECURE_COOKIES=true
    4. A production frontend build:        cd frontend; npm run build

  Usage:
    powershell -ExecutionPolicy Bypass -File scripts\start-public.ps1

  It starts Qdrant, the API, the worker and the production frontend (if they are not already running), then opens
  the tunnel and prints the public https://....trycloudflare.com link. Keep this window open: closing it (or
  pressing Ctrl+C) takes the site offline. The link changes every time the tunnel starts.
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Cloudflared = Join-Path $Root "tools\cloudflared\cloudflared.exe"

function Test-Port([int]$Port) {
  try { $c = New-Object Net.Sockets.TcpClient; $c.Connect("127.0.0.1", $Port); $c.Close(); return $true } catch { return $false }
}
function Start-Part([string]$Name, [int]$Port, [string]$Script) {
  if (Test-Port $Port) { Write-Host "  $Name already running (port $Port)" -ForegroundColor DarkGray; return }
  Write-Host "  starting $Name..." -ForegroundColor Cyan
  Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $Script -WindowStyle Minimized
}

if (-not (Test-Path $Cloudflared)) { throw "cloudflared.exe not found at $Cloudflared" }
$envFile = Get-Content (Join-Path $Root ".env") -ErrorAction Stop
if (-not ($envFile | Where-Object { $_ -match '^REGISTRATION_INVITE_CODE=\S+' }) -and
    -not ($envFile | Where-Object { $_ -match '^REGISTRATION_ENABLED=false' })) {
  throw "Set REGISTRATION_INVITE_CODE (or REGISTRATION_ENABLED=false) in .env before going public."
}
if (-not (Test-Path (Join-Path $Root "frontend\.next\BUILD_ID"))) { throw "No production build: run 'npm run build' in frontend first." }

Write-Host "== CodeMind services" -ForegroundColor Green
Start-Part "Qdrant" 6333 "& '$Root\scripts\start-qdrant.ps1'"
Start-Part "API" 8000 "& '$Root\scripts\start-api.ps1'"
# The worker has no port: start it only if no worker process is running.
$worker = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'sqlite_job_worker' }
if ($worker) { Write-Host "  worker already running" -ForegroundColor DarkGray }
else { Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", "& '$Root\scripts\start-worker.ps1'" -WindowStyle Minimized; Write-Host "  starting worker..." -ForegroundColor Cyan }
Start-Part "frontend (production)" 5173 "Set-Location '$Root\frontend'; npm run start"

Write-Host "  waiting for the API and frontend..." -ForegroundColor DarkGray
for ($i = 0; $i -lt 60 -and -not ((Test-Port 8000) -and (Test-Port 5173)); $i++) { Start-Sleep 2 }
if (-not ((Test-Port 8000) -and (Test-Port 5173))) { throw "The API or frontend did not start; check their windows." }

$invite = ($envFile | Where-Object { $_ -match '^REGISTRATION_INVITE_CODE=' }) -replace '^REGISTRATION_INVITE_CODE=', ''
Write-Host ""
Write-Host "== Opening the public tunnel" -ForegroundColor Green
Write-Host "  Look for the line with https://....trycloudflare.com below: that is your public link."
if ($invite) { Write-Host "  Invite code for new accounts: $invite" -ForegroundColor Yellow }
Write-Host "  Keep this window open. Ctrl+C takes the site offline."
Write-Host ""
& $Cloudflared tunnel --no-autoupdate --url http://localhost:5173
