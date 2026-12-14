"""Measure ingestion latency: upload a ZIP through the API, wait for the job, and report per-stage durations
from the worker's job events (data/codemind.db). Writes data/e2e/ingestion_<ts>.json.

Usage: backend\\.venv\\Scripts\\python.exe scripts\\measure_ingestion.py [--zip data\\demo\\taskvault.zip] [--job-id ID]
--job-id reports an existing job instead of importing (used for the pre-change baseline).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def stage_report(job_id: str) -> dict:
    c = sqlite3.connect(ROOT / "data" / "codemind.db", timeout=60)
    job = c.execute("select job_type,status,started_at,finished_at from indexing_jobs where id=?", (job_id,)).fetchone()
    ev = c.execute("select created_at,stage,message from job_events where job_id=? order by id", (job_id,)).fetchall()
    stages: dict[str, float] = {}
    order: list[str] = []
    for (t, s, _m), nxt in zip(ev, ev[1:] + [(job[3], "end", "")]):
        a, b = datetime.fromisoformat(t), datetime.fromisoformat(nxt[0])
        if s not in stages:
            stages[s] = 0.0
            order.append(s)
        stages[s] += (b - a).total_seconds()
    total = (datetime.fromisoformat(job[3]) - datetime.fromisoformat(job[2])).total_seconds()
    return {"job_id": job_id, "job_type": job[0], "status": job[1], "total_seconds": round(total, 1),
            "stages_seconds": {s: round(stages[s], 1) for s in order}, "last_message": ev[-1][2] if ev else None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--zip", default=str(ROOT / "data" / "demo" / "taskvault.zip"))
    ap.add_argument("--job-id")
    ap.add_argument("--label", default="after")
    a = ap.parse_args()
    if a.job_id:
        rep = stage_report(a.job_id)
    else:
        c = httpx.Client(base_url=a.base, timeout=300)
        r = c.post("/api/auth/register", json={"email": f"ingest-{uuid.uuid4().hex[:8]}@example.com",
                                               "password": "Ingest-password-123", "display_name": "Ingest"})
        r.raise_for_status()
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        ws = r.json()["default_workspace_id"]
        with open(a.zip, "rb") as fh:
            r = c.post("/api/repositories/upload", data={"workspace_id": ws, "name": "ingest-timing", "external_processing_consent": "true"},
                       files={"file": (Path(a.zip).name, fh, "application/zip")})
        r.raise_for_status()
        job_id = r.json()["job_id"]
        while c.get(f"/api/jobs/{job_id}").json()["status"] not in ("SUCCEEDED", "FAILED", "CANCELLED"):
            time.sleep(1)
        rep = stage_report(job_id)
    rep["label"] = a.label
    out = ROOT / "data" / "e2e" / f"ingestion_{a.label}_{int(time.time())}.json"
    out.write_text(json.dumps(rep, indent=2))
    print(json.dumps(rep, indent=2))
    return 0 if rep["status"] == "SUCCEEDED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
