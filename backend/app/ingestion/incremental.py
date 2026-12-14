"""Refresh / incremental-indexing orchestration helpers.

* ``prepare_source`` brings the repository's source tree to the requested state for a job
  (initial clone, fetch + checkout of the latest branch state, or swapping in a newly uploaded ZIP).
* The incremental diff itself (added / modified / deleted / renamed files, reuse of unchanged
  chunks and cached embeddings, incremental Git history) happens in ``indexer.SnapshotIndexer``.
* ``apply_retention`` removes old READY snapshots that are neither active nor referenced by a
  conversation, keeping at most ``keep`` recent ones.
"""
from __future__ import annotations

import shutil

from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import Conversation, Repository, RepositorySnapshot
from app.database.session import session_scope
from app.ingestion.git_importer import clone_repository, fetch_and_checkout
from app.ingestion.indexer import _credential_token, cleanup_snapshot_data
from app.ingestion.storage import incoming_dir, replace_source, source_dir


def prepare_source(job_type: str, repository_id: str, payload: dict) -> None:
    s = get_settings()
    with session_scope() as db:
        repo = db.get(Repository, repository_id)
        url, branch, cred = repo.source_url, repo.branch, repo.credential_id
    token = _credential_token(cred)
    depth = int(payload.get("depth") or s.max_git_commits)
    src = source_dir(repository_id)
    if job_type == "IMPORT_GITHUB":
        if src.exists() and (src / ".git").exists():
            # retried job: a previous attempt already cloned; bring it up to date instead
            fetch_and_checkout(src, branch, depth, token)
        else:
            if src.exists():
                shutil.rmtree(src, ignore_errors=True)
            clone_repository(url, branch, src, depth, token)
    elif job_type == "REFRESH_GITHUB":
        if not (src / ".git").exists():
            clone_repository(url, branch, src, depth, token)
        else:
            fetch_and_checkout(src, branch, depth, token)
    elif job_type in ("IMPORT_ZIP", "REFRESH_ZIP"):
        token_dir = payload.get("incoming")
        if token_dir:
            inc = incoming_dir(repository_id, token_dir)
            root_rel = payload.get("incoming_root") or ""
            root = inc / root_rel if root_rel else inc
            if root.exists():
                replace_source(repository_id, root)
                shutil.rmtree(inc, ignore_errors=True)
            elif not src.exists():
                raise RuntimeError("Uploaded archive is no longer available; please upload it again")
    elif job_type == "REINDEX":
        if not src.exists():
            raise RuntimeError("Repository source is missing; refresh the repository first")
    else:
        raise ValueError(f"Unknown job type {job_type}")


def apply_retention(repository_id: str, keep: int = 3) -> list[str]:
    removed = []
    with session_scope() as db:
        repo = db.get(Repository, repository_id)
        snaps = db.scalars(select(RepositorySnapshot).where(RepositorySnapshot.repository_id == repository_id,
                                                            RepositorySnapshot.status == "READY")
                           .order_by(RepositorySnapshot.published_at.desc())).all()
        referenced = set(db.scalars(select(Conversation.snapshot_id).where(Conversation.repository_id == repository_id)))
        candidates = [s.id for s in snaps[keep:] if s.id != repo.active_snapshot_id and s.id not in referenced]
        failed = db.scalars(select(RepositorySnapshot.id).where(RepositorySnapshot.repository_id == repository_id,
                                                                RepositorySnapshot.status.in_(["FAILED", "CANCELLED"]))).all()
    for sid in candidates + list(failed):
        cleanup_snapshot_data(sid, delete_row=True)
        removed.append(sid)
    return removed
