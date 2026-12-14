# Native Windows installation (no Docker)

Verified on Windows 10 (19045) with Python 3.12.10, Node.js 24.16 / npm 11.13, Git 2.53 and Qdrant 1.20.3.

## Prerequisites

- Python **3.12** (`py -3.12 --version`)
- Node.js 20+ and npm
- Git for Windows (on `PATH`)
- An NVIDIA API key from <https://build.nvidia.com> with access to the configured models
- ~3 GB free disk (Python deps incl. CPU torch for Docling, Qdrant, models) and ideally 16 GB RAM
  (8 GB works, but Docling PDF/DOCX conversion becomes slow - see TROUBLESHOOTING.md)

## One-time setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

This creates `backend\.venv`, installs `backend\requirements.lock.txt`, runs `npm ci`, downloads the official
Qdrant Windows binary (`qdrant-x86_64-pc-windows-msvc.zip`, v1.20.3) into `tools\qdrant`, creates `.env` from
`.env.example` with a random `APP_SECRET_KEY`, applies migrations, and builds the demo repository and benchmark.

Then edit `.env` and set `NVIDIA_API_KEY=nvapi-...`.

### Manual equivalent

```powershell
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.lock.txt
cd frontend; npm ci; cd ..
copy .env.example .env   # then set NVIDIA_API_KEY and APP_SECRET_KEY
backend\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'backend'); from app.database.migrate import upgrade_to_head; upgrade_to_head()"
backend\.venv\Scripts\python.exe scripts\build_demo_repo.py
backend\.venv\Scripts\python.exe scripts\build_benchmark.py
```

## Start

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1
```

or each process in its own terminal:

```powershell
powershell -File scripts\start-qdrant.ps1     # Qdrant  -> http://127.0.0.1:6333
powershell -File scripts\start-api.ps1        # FastAPI -> http://127.0.0.1:8000  (docs: /docs)
powershell -File scripts\start-worker.ps1     # SQLite-backed indexing worker
powershell -File scripts\start-frontend.ps1   # React   -> http://localhost:5173
```

Check readiness (SQLite, Qdrant, checkpointer, configuration and a live NVIDIA preflight):

```powershell
Invoke-RestMethod http://127.0.0.1:8000/ready | ConvertTo-Json -Depth 5
```

## Data locations

All relative paths in `.env` are resolved against the project root, so the API and worker always share
`data\codemind.db`, `data\checkpoints.db`, `data\repositories\` and `data\qdrant\`. Keep `data\` on a local disk
(not a network share). Back up by stopping all processes and copying `data\`.

## Alternative Qdrant setups

If the native Windows binary cannot be used, run Qdrant natively inside WSL2 (download the Linux release binary and
start it with the same environment variables, then set `QDRANT_URL=http://localhost:6333`), or point `QDRANT_URL` /
`QDRANT_API_KEY` at a managed Qdrant cluster. Hybrid search needs Qdrant >= 1.10 (Query API with prefetch + RRF).
