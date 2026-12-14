"""SQLite-backed durable indexing worker (separate process; no Redis/Celery).

Run:  python -m app.workers.sqlite_job_worker

* Claims jobs atomically with a single ``UPDATE ... WHERE id = (SELECT ...) RETURNING`` statement.
* Holds a lease that a heartbeat thread renews; if the worker dies the lease expires and another
  worker (or this one after restart) reclaims the job. Attempts are bounded by max_attempts.
* Transient failures are re-queued with exponential backoff; permanent failures mark the job
  FAILED; cancellation requests are honoured between pipeline stages/batches.
* Up to MAX_INDEXING_CONCURRENCY jobs run in parallel threads.
"""
from __future__ import annotations

import os
import signal
import socket
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import and_, or_, select, update

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.database.models import IndexingJob, JobEvent, utcnow
from app.database.session import session_scope
from app.ingestion.indexer import JobCancelled
from app.workers.indexing_tasks import fail_job, is_transient, run_job

log = get_logger("codemind.worker")


class Worker:
    def __init__(self, worker_id: str | None = None):
        self.s = get_settings()
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self._stop = threading.Event()
        self._active: set[str] = set()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ claiming
    def claim(self) -> str | None:
        now = utcnow()
        lease = now + timedelta(seconds=self.s.indexing_job_lease_seconds)
        with session_scope() as db:
            self._expire_exhausted(db, now)
            candidate = (
                select(IndexingJob.id)
                .where(IndexingJob.cancel_requested.is_(False))
                .where(IndexingJob.attempts < IndexingJob.max_attempts)
                .where(or_(and_(IndexingJob.status == "QUEUED", IndexingJob.available_at <= now),
                           and_(IndexingJob.status == "RUNNING", IndexingJob.lease_expires_at < now)))
                .order_by(IndexingJob.created_at)
                .limit(1)
                .scalar_subquery()
            )
            res = db.execute(
                update(IndexingJob)
                .where(IndexingJob.id == candidate)
                .where(or_(IndexingJob.status == "QUEUED", IndexingJob.lease_expires_at < now))
                .values(status="RUNNING", lease_owner=self.worker_id, lease_expires_at=lease,
                        attempts=IndexingJob.attempts + 1, started_at=now, error=None)
                .returning(IndexingJob.id, IndexingJob.attempts)
            ).first()
            if res is None:
                return None
            db.add(JobEvent(job_id=res[0], stage="claimed", progress=0,
                            message=f"Claimed by worker (attempt {res[1]})"))
            return res[0]

    def _expire_exhausted(self, db, now) -> None:
        """Jobs whose lease expired after their final attempt are marked FAILED."""
        stale = db.scalars(select(IndexingJob).where(IndexingJob.status == "RUNNING", IndexingJob.lease_expires_at < now,
                                                     IndexingJob.attempts >= IndexingJob.max_attempts)).all()
        for j in stale:
            j.status = "FAILED"
            j.error = (j.error or "") + " Worker lease expired after the final attempt."
            j.finished_at = now
        # queued jobs that were cancelled before being claimed
        for j in db.scalars(select(IndexingJob).where(IndexingJob.status == "QUEUED", IndexingJob.cancel_requested.is_(True))):
            j.status = "CANCELLED"
            j.finished_at = now

    def _heartbeat(self, job_id: str, done: threading.Event) -> None:
        interval = max(5, self.s.indexing_job_lease_seconds // 3)
        while not done.wait(interval):
            with session_scope() as db:
                db.execute(update(IndexingJob).where(IndexingJob.id == job_id, IndexingJob.lease_owner == self.worker_id)
                           .values(lease_expires_at=utcnow() + timedelta(seconds=self.s.indexing_job_lease_seconds)))

    # ------------------------------------------------------------------ execution
    def execute(self, job_id: str) -> None:
        done = threading.Event()
        hb = threading.Thread(target=self._heartbeat, args=(job_id, done), daemon=True)
        hb.start()
        try:
            log.info("Job %s started", job_id)
            run_job(job_id)
            log.info("Job %s succeeded", job_id)
        except JobCancelled as exc:
            log.info("Job %s cancelled", job_id)
            fail_job(job_id, exc, cancelled=True)
        except Exception as exc:  # noqa: BLE001
            self._handle_failure(job_id, exc)
        finally:
            done.set()
            with self._lock:
                self._active.discard(job_id)

    def _handle_failure(self, job_id: str, exc: Exception) -> None:
        with session_scope() as db:
            job = db.get(IndexingJob, job_id)
            attempts, max_attempts = (job.attempts, job.max_attempts) if job else (99, 0)
        if is_transient(exc) and attempts < max_attempts:
            delay = min(300, 10 * (2 ** (attempts - 1)))
            log.warning("Job %s transient failure (attempt %s/%s), retrying in %ss: %s", job_id, attempts, max_attempts, delay, exc)
            with session_scope() as db:
                job = db.get(IndexingJob, job_id)
                job.status = "QUEUED"
                job.lease_owner = None
                job.available_at = utcnow() + timedelta(seconds=delay)
                job.error = f"{type(exc).__name__}: {str(exc)[:1000]}"
                job.message = f"Transient failure; retry {attempts + 1}/{max_attempts} in {delay}s"
                db.add(JobEvent(job_id=job_id, stage=job.stage, progress=job.progress, level="warning", message=job.message))
            return
        log.error("Job %s failed permanently: %s", job_id, exc, exc_info=not isinstance(exc, (RuntimeError, ValueError)))
        fail_job(job_id, exc)

    def run_forever(self) -> None:
        conc = max(1, self.s.max_indexing_concurrency)
        log.info("Worker %s started (concurrency=%s, poll=%ss)", self.worker_id, conc, self.s.indexing_worker_poll_seconds)
        with ThreadPoolExecutor(max_workers=conc, thread_name_prefix="indexer") as pool:
            while not self._stop.is_set():
                with self._lock:
                    free = conc - len(self._active)
                claimed_any = False
                while free > 0:
                    try:
                        job_id = self.claim()
                    except Exception as exc:  # database locked etc.: try again next poll
                        log.warning("Claim failed: %s", exc)
                        job_id = None
                    if not job_id:
                        break
                    claimed_any = True
                    with self._lock:
                        self._active.add(job_id)
                    pool.submit(self.execute, job_id)
                    free -= 1
                if not claimed_any:
                    self._stop.wait(self.s.indexing_worker_poll_seconds)
        log.info("Worker stopped")

    def run_once(self) -> bool:
        """Claim and run a single job synchronously (used by tests/scripts)."""
        job_id = self.claim()
        if not job_id:
            return False
        with self._lock:
            self._active.add(job_id)
        self.execute(job_id)
        return True

    def stop(self, *_args) -> None:
        self._stop.set()


def main() -> None:
    configure_logging()
    s = get_settings()
    missing = s.missing_required()
    if missing:
        raise SystemExit(f"Missing required configuration: {', '.join(missing)}")
    from app.database.migrate import upgrade_to_head

    upgrade_to_head()
    w = Worker()
    signal.signal(signal.SIGINT, w.stop)
    signal.signal(signal.SIGTERM, w.stop)
    w.run_forever()


if __name__ == "__main__":
    main()
