<#
.SYNOPSIS
  Opens four PowerShell windows: Qdrant, API, indexing worker, frontend.
  First start can take a few minutes on slow disks (Python/torch imports).
#>
$Here = $PSScriptRoot
foreach ($s in @("start-qdrant.ps1", "start-api.ps1", "start-worker.ps1", "start-frontend.ps1")) {
  Start-Process powershell -ArgumentList "-NoExit", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $Here $s)
  Start-Sleep -Seconds 3
}
Write-Host "Started. Open http://localhost:5173 once the API reports 'Application startup complete'." -ForegroundColor Green
Write-Host "Health: http://127.0.0.1:8000/ready" -ForegroundColor Green
