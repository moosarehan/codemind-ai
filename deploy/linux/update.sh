#!/usr/bin/env bash
# CodeMind AI - pull the latest code from GitHub and restart (data/ and .env are kept).
set -euo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$APP_DIR"
git pull --ff-only
grep -vE '^(pywin32|win32_setctime)==' backend/requirements.lock.txt > /tmp/codemind-requirements.linux.txt
backend/.venv/bin/python -m pip install -r /tmp/codemind-requirements.linux.txt
rm -f /tmp/codemind-requirements.linux.txt
(cd frontend && npm ci --no-audit --no-fund && CODEMIND_SECURE_COOKIES=true npm run build)
(cd backend && .venv/bin/python -c "from app.database.migrate import upgrade_to_head; upgrade_to_head()")
sudo systemctl restart codemind-api codemind-worker codemind-frontend
bash deploy/linux/status.sh
