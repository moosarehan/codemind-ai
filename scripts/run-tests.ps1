<#
.SYNOPSIS
  Runs the automated tests. Deterministic suites need only Qdrant for the 'qdrant' marker;
  'live' tests call the real NVIDIA API and are reported separately.
#>
param([switch]$Live)
$Root = Split-Path -Parent $PSScriptRoot
Set-Location "$Root\backend"
Write-Host "== Backend unit/integration tests (no NVIDIA calls)" -ForegroundColor Cyan
& .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -m "not live"
if ($Live) {
  Write-Host "== LIVE NVIDIA integration tests" -ForegroundColor Cyan
  & .\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -m live -rA
}
Set-Location "$Root\frontend"
Write-Host "== Frontend type check, lint and unit tests" -ForegroundColor Cyan
npm run typecheck
npm run lint
npm test
Write-Host "== Frontend end-to-end (needs the full stack running: scripts\start-all.ps1)" -ForegroundColor Cyan
Write-Host "   npx playwright test e2e/security.spec.ts e2e/visual.spec.ts   (fast)"
Write-Host "   npx playwright test e2e/app.spec.ts                           (full flow; indexes the demo ZIP, can take an hour)"
