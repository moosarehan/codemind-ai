"""SQLite-backed worker: atomic claiming, lease recovery, transient retries, permanent failure,
cancellation, and that a failed snapshot is never published."""
from __future__ import annotations

import threading
from datetime import timedelta

import httpx

from app.database.models import IndexingJob, RepositorySnapshot, utcnow
from app.ingestion.indexer import IndexingBlocked, JobCancelled
from app.workers import indexing_tasks, sqlite_job_worker
from app.workers.sqlite_job_worker import Worker

from .conftest import make_user_repo


def _job(db, repo, snap, **kw):
    j = IndexingJob(repository_id=repo.id, snapshot_id=snap.id, job_type="REINDEX", max_attempts=kw.pop("max_attempts", 3), **kw)
    db.add(j)
    db.commit()
    return j.id


def _fresh(db, email):
    u, ws, repo, snap, conv = make_user_repo(db, email, snapshot_status="PENDING")
    repo.active_snapshot_id = None
    db.commit()
    return repo, snap


def test_claim_is_atomic_across_workers(db):
    repo, snap = _fresh(db, "claim@example.com")
    jid = _job(db, repo, snap)
    results = []
    barrier = threading.Barrier(4)

    def go():
        barrier.wait()
        try:
            results.append(Worker().claim())
        except Exception:
            results.append(None)

    ts = [threading.Thread(target=go) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    claimed = [r for r in results if r]
    assert claimed.count(jid) == 1
    db.expire_all()
    assert db.get(IndexingJob, jid).status == "RUNNING"


def test_expired_lease_is_recovered(db):
    repo, snap = _fresh(db, "lease@example.com")
    jid = _job(db, repo, snap, status="RUNNING", attempts=1, lease_owner="dead-worker",
               lease_expires_at=utcnow() - timedelta(seconds=5))
    w = Worker()
    assert w.claim() == jid
    db.expire_all()
    j = db.get(IndexingJob, jid)
    assert j.attempts == 2 and j.lease_owner == w.worker_id


def test_live_lease_not_stolen(db):
    repo, snap = _fresh(db, "live@example.com")
    _job(db, repo, snap, status="RUNNING", attempts=1, lease_owner="alive", lease_expires_at=utcnow() + timedelta(minutes=5))
    assert Worker().claim() is None


def test_transient_failure_requeued_then_permanent_failure(db, monkeypatch):
    repo, snap = _fresh(db, "retry@example.com")
    jid = _job(db, repo, snap, max_attempts=2)

    def boom(job_id):
        raise httpx.ConnectError("qdrant down")

    monkeypatch.setattr(sqlite_job_worker, "run_job", boom)
    w = Worker()
    assert w.run_once()
    db.expire_all()
    j = db.get(IndexingJob, jid)
    assert j.status == "QUEUED" and j.available_at.replace(tzinfo=None) > utcnow().replace(tzinfo=None) and "ConnectError" in j.error
    j.available_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert w.run_once()
    db.expire_all()
    j = db.get(IndexingJob, jid)
    assert j.status == "FAILED" and j.attempts == 2
    assert db.get(RepositorySnapshot, snap.id).status == "FAILED"


def test_blocked_job_fails_without_retry(db, monkeypatch):
    repo, snap = _fresh(db, "blocked@example.com")
    jid = _job(db, repo, snap)
    monkeypatch.setattr(sqlite_job_worker, "run_job", lambda job_id: (_ for _ in ()).throw(IndexingBlocked("no consent")))
    Worker().run_once()
    db.expire_all()
    assert db.get(IndexingJob, jid).status == "FAILED" and db.get(IndexingJob, jid).attempts == 1


def test_cancellation(db, monkeypatch):
    repo, snap = _fresh(db, "cancel@example.com")
    jid = _job(db, repo, snap)

    def cancelled(job_id):
        raise JobCancelled()

    monkeypatch.setattr(sqlite_job_worker, "run_job", cancelled)
    Worker().run_once()
    db.expire_all()
    assert db.get(IndexingJob, jid).status == "CANCELLED"
    assert db.get(RepositorySnapshot, snap.id).status == "CANCELLED"
    # queued job with cancel flag is never claimed
    jid2 = _job(db, repo, snap, cancel_requested=True)
    assert Worker().claim() is None
    db.expire_all()
    assert db.get(IndexingJob, jid2).status == "CANCELLED"


def test_reporter_check_cancel(db):
    repo, snap = _fresh(db, "rep@example.com")
    jid = _job(db, repo, snap)
    rep = indexing_tasks.JobReporter(jid)
    rep.progress("parsing", 10, "x")
    rep.check_cancel()
    j = db.get(IndexingJob, jid)
    j.cancel_requested = True
    db.commit()
    try:
        rep.check_cancel()
        raise AssertionError("expected JobCancelled")
    except JobCancelled:
        pass


def test_transient_classification():
    from app.ingestion.git_importer import GitError
    from app.integrations.model_provider import ProviderAuthError, ProviderError

    assert indexing_tasks.is_transient(ProviderError("5xx"))
    assert not indexing_tasks.is_transient(ProviderAuthError("401"))
    assert indexing_tasks.is_transient(GitError("git fetch failed: connection timed out"))
    assert not indexing_tasks.is_transient(GitError("Repository is not accessible"))
    assert not indexing_tasks.is_transient(ValueError("bug"))
