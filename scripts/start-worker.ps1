# Starts the SQLite-backed indexing worker (separate process; safe to restart - jobs resume via leases).
$Root = Split-Path -Parent $PSScriptRoot
Set-Location "$Root\backend"
& .\.venv\Scripts\python.exe -m app.workers.sqlite_job_worker
