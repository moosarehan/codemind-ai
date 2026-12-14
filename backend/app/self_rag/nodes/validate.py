"""Node 1 - input validation (authorization, scope, snapshot state, question)."""
from __future__ import annotations

import time

from langchain_core.runnables import RunnableConfig
from sqlalchemy import select

from app.core.security import workspace_role
from app.database.models import Conversation, Repository, RepositorySnapshot
from app.database.session import session_scope

from .base import event, services, traced

MAX_QUESTION_CHARS = 4000


@traced("validate_input")
async def validate_input(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    s = services(config).settings
    errors: list[str] = []
    q = (state.get("original_question") or "").strip()
    if not q:
        errors.append("The question is empty.")
    elif len(q) > MAX_QUESTION_CHARS:
        errors.append(f"The question is too long (max {MAX_QUESTION_CHARS} characters).")
    with session_scope() as db:
        repo = db.get(Repository, state.get("repository_id") or "")
        snap = db.get(RepositorySnapshot, state.get("snapshot_id") or "")
        conv = db.scalar(select(Conversation).where(Conversation.thread_id == state.get("thread_id")))
        role = workspace_role(db, state.get("user_id") or "", state.get("workspace_id") or "")
        if role is None:
            errors.append("You are not a member of this workspace.")
        if repo is None or repo.workspace_id != state.get("workspace_id"):
            errors.append("Repository not found in this workspace.")
        elif not repo.external_processing_consent:
            errors.append("This repository has not been authorized for processing by the configured NVIDIA model service.")
        if snap is None or snap.repository_id != state.get("repository_id"):
            errors.append("Repository snapshot not found.")
        elif snap.status != "READY":
            errors.append(f"Repository snapshot is not ready (status: {snap.status}).")
        elif snap.embedding_model != s.dense_embedding_model or snap.collection_name != state.get("collection"):
            errors.append("This snapshot was indexed with a different embedding configuration; refresh (re-index) "
                          "the repository before chatting.")
        if conv is None or conv.user_id != state.get("user_id") or conv.repository_id != state.get("repository_id"):
            errors.append("Conversation thread not found for this user and repository.")
    if errors:
        return {"errors": errors, "final_status": "rejected",
                "final_answer": "I can't process this request: " + " ".join(errors),
                **event(state, "validate_input", "Request rejected: " + "; ".join(errors), {"errors": errors}, "error", t0)}
    return event(state, "validate_input", "Request validated (authorized user, ready snapshot, owned thread).",
                 {"question_chars": len(q)}, started=t0)
