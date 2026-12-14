"""Conversation (thread) management. Ownership lives in codemind.db; graph state in checkpoints.db."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import audit, get_current_user, require_conversation, require_repository
from app.database.models import Citation, Conversation, Message, ReflectionReport, Repository, RepositorySnapshot, User
from app.database.session import get_db

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


class ConversationIn(BaseModel):
    repository_id: str
    title: str | None = Field(default=None, max_length=300)
    snapshot_id: str | None = None


class ConversationPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    snapshot_id: str | None = None


def conv_out(db: Session, c: Conversation) -> dict:
    repo = db.get(Repository, c.repository_id) if c.repository_id else None
    snap = db.get(RepositorySnapshot, c.snapshot_id) if c.snapshot_id else None
    n = db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == c.id))
    return {"id": c.id, "thread_id": c.thread_id, "title": c.title, "repository_id": c.repository_id,
            "repository_name": repo.name if repo else None, "workspace_id": c.workspace_id, "snapshot_id": c.snapshot_id,
            "snapshot_commit": snap.commit_sha if snap else None,
            "is_latest_snapshot": bool(repo and c.snapshot_id == repo.active_snapshot_id),
            "message_count": n, "created_at": c.created_at, "updated_at": c.updated_at, "busy": bool(c.active_run_id)}


@router.post("", status_code=201)
def create_conversation(body: ConversationIn, request: Request, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    repo = require_repository(db, user, body.repository_id)
    snapshot_id = body.snapshot_id or repo.active_snapshot_id
    snap = db.get(RepositorySnapshot, snapshot_id) if snapshot_id else None
    if not snap or snap.repository_id != repo.id or snap.status != "READY":
        raise HTTPException(status.HTTP_409_CONFLICT, "The repository has no ready (indexed) snapshot yet")
    c = Conversation(user_id=user.id, workspace_id=repo.workspace_id, repository_id=repo.id, snapshot_id=snap.id,
                     title=body.title or "New conversation")
    db.add(c)
    db.commit()
    audit(db, user.id, "conversation.create", "conversation", c.id, request)
    return conv_out(db, c)


@router.get("")
def list_conversations(repository_id: str | None = None, limit: int = 50, offset: int = 0,
                       user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    limit = max(1, min(limit, 200))
    q = select(Conversation).where(Conversation.user_id == user.id)
    if repository_id:
        require_repository(db, user, repository_id)
        q = q.where(Conversation.repository_id == repository_id)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(Conversation.updated_at.desc()).limit(limit).offset(offset)).all()
    return {"items": [conv_out(db, c) for c in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/{thread_id}")
def get_conversation(thread_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return conv_out(db, require_conversation(db, user, thread_id))


@router.patch("/{thread_id}")
def patch_conversation(thread_id: str, body: ConversationPatch, user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    c = require_conversation(db, user, thread_id)
    if body.title:
        c.title = body.title.strip()
    if body.snapshot_id and body.snapshot_id != c.snapshot_id:
        snap = db.get(RepositorySnapshot, body.snapshot_id)
        if not snap or snap.repository_id != c.repository_id or snap.status != "READY":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Snapshot is not a ready snapshot of this repository")
        old = c.snapshot_id
        c.snapshot_id = snap.id
        db.add(Message(conversation_id=c.id, role="system", content=f"Switched repository snapshot "
                       f"{(db.get(RepositorySnapshot, old).commit_sha or old)[:12] if old and db.get(RepositorySnapshot, old) else old} -> "
                       f"{(snap.commit_sha or snap.id)[:12]}. Earlier answers refer to the previous snapshot.",
                       snapshot_id=snap.id, status="COMPLETE", meta={"type": "snapshot_transition", "from": old, "to": snap.id}))
    db.commit()
    return conv_out(db, c)


@router.delete("/{thread_id}", status_code=204)
async def delete_conversation(thread_id: str, request: Request, user: User = Depends(get_current_user),
                              db: Session = Depends(get_db)):
    c = require_conversation(db, user, thread_id)
    if c.active_run_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "A question is still being processed in this conversation")
    db.delete(c)
    db.commit()
    cm = getattr(request.app.state, "checkpoints", None)
    if cm is not None:
        await cm.delete_thread(thread_id)  # remove graph checkpoints too
    audit(db, user.id, "conversation.delete", "conversation", None, request)


@router.get("/{thread_id}/messages")
def list_messages(thread_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = require_conversation(db, user, thread_id)
    msgs = db.scalars(select(Message).where(Message.conversation_id == c.id).order_by(Message.created_at)).all()
    out = []
    for m in msgs:
        cites = db.scalars(select(Citation).where(Citation.message_id == m.id).order_by(Citation.number)).all()
        rep = db.scalar(select(ReflectionReport).where(ReflectionReport.message_id == m.id))
        out.append({"id": m.id, "role": m.role, "content": m.content, "status": m.status, "run_id": m.run_id,
                    "snapshot_id": m.snapshot_id, "created_at": m.created_at, "meta": m.meta,
                    "citations": [citation_out(x) for x in cites],
                    "reflection": summary_of(rep) if rep else None})
    return out


def citation_out(c: Citation) -> dict:
    return {"number": c.number, "evidence_id": c.evidence_id, "source_type": c.source_type, "label": c.label,
            "file_path": c.file_path, "start_line": c.start_line, "end_line": c.end_line, "page_number": c.page_number,
            "commit_sha": c.commit_sha, "url": c.url, "chunk_id": c.chunk_id, "snapshot_id": c.snapshot_id}


def summary_of(rep: ReflectionReport) -> dict:
    r = rep.report or {}
    return {"id": rep.id, "retrieval_required": rep.retrieval_required, "grounding_label": rep.grounding_label,
            "usefulness_score": rep.usefulness_score, "sufficiency_status": rep.sufficiency_status,
            "retrieval_attempts": rep.retrieval_attempts, "generation_attempts": rep.generation_attempts,
            "llm_calls": rep.llm_calls, "latency_ms": rep.latency_ms, "route": r.get("route", []),
            "final_status": r.get("final_status")}
