# Starts the FastAPI backend on http://127.0.0.1:8000 (OpenAPI docs at /docs).
$Root = Split-Path -Parent $PSScriptRoot
Set-Location "$Root\backend"
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
