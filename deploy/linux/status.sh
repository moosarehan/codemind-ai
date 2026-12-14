#!/usr/bin/env bash
# CodeMind AI - quick health check on the server.
set -uo pipefail
for s in codemind-qdrant codemind-api codemind-worker codemind-frontend caddy; do
  printf '%-20s %s\n' "$s" "$(systemctl is-active "$s")"
done
echo
printf 'API ready:     '; curl -s -m 10 http://127.0.0.1:8000/ready || echo "not reachable"
echo
printf 'Frontend:      '; curl -s -o /dev/null -m 10 -w '%{http_code}\n' http://127.0.0.1:5173/ || echo "not reachable"
echo
echo "Logs: journalctl -u codemind-api -n 100 --no-pager   (or codemind-worker, codemind-frontend, codemind-qdrant, caddy)"
