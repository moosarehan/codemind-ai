"""Job execution: source preparation + snapshot indexing, with progress, cancellation and
transient-vs-permanent error classification."""
from __future__ import annotations

import sqlite3
import time

import httpx
from sqlalchemy import update
from sqlalchemy.exc import OperationalError

from app.core.logging import get_logger
from app.database.models import IndexingJob, JobEvent, Repository, RepositorySnapshot, utcnow
from app.database.session import session_scope
from app.ingestion.git_importer import GitError
from app.ingestion.incremental import apply_retention, prepare_source
from app.ingestion.indexer import IndexingBlocked, JobCancelled, SnapshotIndexer, cleanup_snapshot_data
from app.integrations.model_provider import ProviderError

log = get_logger(__name__)


class JobReporter:
    def __init__(self, job_id: str):
        self.job_id = job_id
        self._last_write = 0.0
        self._last_stage = None

    def progress(self, stage: str, pct: float, message: str) -> None:
        now = time.monotonic()
        stage_changed = stage != self._last_stage
        if not stage_changed and now - self._last_write < 0.75 and pct < 100:
            return
        self._last_write = now
        self._last_stage = stage
        with session_scope() as db:
            db.execute(update(IndexingJob).where(IndexingJob.id == self.job_id)
                       .values(stage=stage, progress=round(min(100.0, pct), 1), message=message[:500]))
            db.add(JobEvent(job_id=self.job_id, stage=stage, progress=round(min(100.0, pct), 1), message=message[:500]))

    def check_cancel(self) -> None:
        with session_scope() as db:
            job = db.get(IndexingJob, self.job_id)
            if job is None or job.cancel_requested:
                raise JobCancelled()


def is_transient(exc: Exception) -> bool:
    if isinstance(exc, (IndexingBlocked, JobCancelled)):
        return False
    if isinstance(exc, ProviderError):
        return bool(getattr(exc, "transient", True))
    if isinstance(exc, (httpx.TransportError, httpx.TimeoutException, OperationalError, sqlite3.OperationalError,
                        ConnectionError, TimeoutError)):
        return True
    if isinstance(exc, GitError):
        msg = str(exc).lower()
        return any(k in msg for k in ("timed out", "could not resolve", "connection", "early eof", "rpc failed"))
    # Qdrant client errors (connection refused etc.)
    return type(exc).__module__.startswith("qdrant_client") and "Unexpected Response: 4" not in str(exc)


def run_job(job_id: str) -> None:
    """Execute one claimed job. Final job state is written here (except retries, handled by caller)."""
    rep = JobReporter(job_id)
    with session_scope() as db:
        job = db.get(IndexingJob, job_id)
        job_type, repo_id, snap_id, payload = job.job_type, job.repository_id, job.snapshot_id, job.payload or {}
    rep.progress("preparing", 1, f"Preparing repository source ({job_type})")
    rep.check_cancel()
    prepare_source(job_type, repo_id, payload)
    rep.check_cancel()
    stats = SnapshotIndexer(repo_id, snap_id, rep.progress, rep.check_cancel).run()
    try:
        apply_retention(repo_id, keep=int(payload.get("retain_snapshots", 3)))
    except Exception as exc:  # retention is best-effort
        log.warning("Retention cleanup failed for %s: %s", repo_id, exc)
    with session_scope() as db:
        job = db.get(IndexingJob, job_id)
        job.status = "SUCCEEDED"
        job.progress = 100
        job.finished_at = utcnow()
        job.lease_owner = None
        job.message = f"Indexed {stats['chunks']} chunks from {stats['files']} files"
        job.payload = {**(job.payload or {}), "stats": stats}


def fail_job(job_id: str, exc: Exception, cancelled: bool = False) -> None:
    with session_scope() as db:
        job = db.get(IndexingJob, job_id)
        if job is None:
            return
        snap_id, repo_id = job.snapshot_id, job.repository_id
    if snap_id:
        cleanup_snapshot_data(snap_id, delete_row=False)
    with session_scope() as db:
        job = db.get(IndexingJob, job_id)
        job.status = "CANCELLED" if cancelled else "FAILED"
        job.error = None if cancelled else f"{type(exc).__name__}: {str(exc)[:1500]}"
        job.message = "Cancelled by user" if cancelled else f"Failed: {str(exc)[:300]}"
        job.finished_at = utcnow()
        job.lease_owner = None
        db.add(JobEvent(job_id=job_id, stage=job.stage, progress=job.progress, level="error" if not cancelled else "info",
                        message=job.message))
        snap = db.get(RepositorySnapshot, snap_id) if snap_id else None
        if snap is not None:
            snap.status = "CANCELLED" if cancelled else "FAILED"
            snap.error = job.error
        repo = db.get(Repository, repo_id)
        if repo is not None and not repo.active_snapshot_id:
            repo.status = "CANCELLED" if cancelled else "FAILED"
