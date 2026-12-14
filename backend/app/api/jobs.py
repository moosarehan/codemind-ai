"""Indexing job status, Server-Sent Events progress stream and cancellation."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import sse
from app.api.repositories import job_brief
from app.core.security import audit, get_current_user, require_repository
from app.database.models import IndexingJob, JobEvent, User
from app.database.session import get_db, session_scope

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _job(db: Session, user: User, job_id: str) -> IndexingJob:
    job = db.get(IndexingJob, job_id)
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    require_repository(db, user, job.repository_id)
    return job


@router.get("/{job_id}")
def get_job(job_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _job(db, user, job_id)
    events = db.scalars(select(JobEvent).where(JobEvent.job_id == job.id).order_by(JobEvent.id.desc()).limit(50)).all()
    return {**job_brief(job), "repository_id": job.repository_id, "stats": (job.payload or {}).get("stats"),
            "events": [{"id": e.id, "stage": e.stage, "progress": e.progress, "level": e.level, "message": e.message,
                        "created_at": e.created_at} for e in reversed(events)]}


@router.get("/{job_id}/events")
async def job_events(job_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _job(db, user, job_id)
    db.close()

    async def stream():
        last_event = 0
        idle = 0
        while True:
            if await request.is_disconnected():
                break
            with session_scope() as s:
                job = s.get(IndexingJob, job_id)
                if job is None:
                    yield sse("error", {"message": "Job deleted"})
                    break
                events = s.scalars(select(JobEvent).where(JobEvent.job_id == job_id, JobEvent.id > last_event)
                                   .order_by(JobEvent.id).limit(200)).all()
                for e in events:
                    last_event = e.id
                    yield sse("progress", {"stage": e.stage, "progress": e.progress, "message": e.message, "level": e.level})
                snapshot = job_brief(job)
            yield sse("status", snapshot)
            if snapshot["status"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
                yield sse("done", snapshot)
                break
            idle += 1
            await asyncio.sleep(1.0)
            if idle > 3600:
                break

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/{job_id}/cancel")
def cancel_job(job_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = _job(db, user, job_id)
    require_repository(db, user, job.repository_id, "member")
    if job.status in ("SUCCEEDED", "FAILED", "CANCELLED"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"Job already {job.status.lower()}")
    job.cancel_requested = True
    if job.status == "QUEUED":
        job.status = "CANCELLED"
        from app.database.models import RepositorySnapshot, utcnow

        job.finished_at = utcnow()
        snap = db.get(RepositorySnapshot, job.snapshot_id) if job.snapshot_id else None
        if snap:
            snap.status = "CANCELLED"
    db.add(JobEvent(job_id=job.id, stage=job.stage, progress=job.progress, message="Cancellation requested"))
    db.commit()
    audit(db, user.id, "job.cancel", "job", job.id, request)
    return job_brief(job)
