"""Repository import, management, tree and source viewer endpoints."""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import audit, decrypt_secret, get_current_user, require_repository, require_workspace
from app.database.models import (
    Chunk,
    Commit,
    CommitFileChange,
    Conversation,
    DependencyEdge,
    IndexingJob,
    IntegrationCredential,
    Issue,
    PullRequest,
    Repository,
    RepositoryFile,
    RepositorySnapshot,
    Symbol,
    User,
    utcnow,
)
from app.database.session import get_db, session_scope
from app.ingestion.git_importer import GitError, InvalidRepositoryURL, list_remote_branches, parse_repo_url, validate_branch
from app.ingestion.secret_scanner import redact_text
from app.ingestion.storage import delete_repository_storage, incoming_dir, read_blob, repo_root
from app.ingestion.zip_importer import UnsafeArchiveError, extract_zip, validate_zip_upload
from app.loaders.base import CHUNKER_VERSION
from app.vectorstore.indexing import delete_repository_points

router = APIRouter(prefix="/api/repositories", tags=["repositories"])


class GitHubConnectIn(BaseModel):
    workspace_id: str
    url: str = Field(max_length=300)
    branch: str | None = Field(default=None, max_length=255)
    name: str | None = Field(default=None, max_length=200)
    credential_id: str | None = None
    external_processing_consent: bool = False
    import_github_issues: bool = True
    max_issues: int = Field(default=100, ge=0, le=1000)
    history_depth: int | None = Field(default=None, ge=1, le=5000)
    exclude_patterns: list[str] = Field(default_factory=list, max_length=50)
    jira_project_key: str | None = Field(default=None, max_length=30)


def repo_out(db: Session, r: Repository) -> dict:
    snap = db.get(RepositorySnapshot, r.active_snapshot_id) if r.active_snapshot_id else None
    job = db.scalar(select(IndexingJob).where(IndexingJob.repository_id == r.id).order_by(IndexingJob.created_at.desc()).limit(1))
    s = get_settings()
    return {
        "id": r.id, "workspace_id": r.workspace_id, "name": r.name, "source_kind": r.source_kind,
        "source_url": r.source_url, "branch": r.branch, "status": r.status,
        "git_history_available": r.git_history_available, "git_history_note": r.git_history_note,
        "external_processing_consent": r.external_processing_consent, "created_at": r.created_at,
        "updated_at": r.updated_at,
        "active_snapshot": snapshot_out(snap) if snap else None,
        "reindex_required": bool(snap and (snap.embedding_model != s.dense_embedding_model or snap.chunker_version != CHUNKER_VERSION)),
        "latest_job": job_brief(job) if job else None,
    }


def snapshot_out(s: RepositorySnapshot) -> dict:
    return {"id": s.id, "commit_sha": s.commit_sha, "branch": s.branch, "status": s.status, "file_count": s.file_count,
            "chunk_count": s.chunk_count, "symbol_count": s.symbol_count, "commit_count": s.commit_count,
            "embedding_model": s.embedding_model, "embedding_dimensions": s.embedding_dimensions,
            "history_truncated": s.history_truncated, "created_at": s.created_at, "published_at": s.published_at,
            "error": s.error, "parent_snapshot_id": s.parent_snapshot_id}


def job_brief(j: IndexingJob) -> dict:
    return {"id": j.id, "job_type": j.job_type, "status": j.status, "stage": j.stage, "progress": j.progress,
            "message": j.message, "error": j.error, "attempts": j.attempts, "created_at": j.created_at,
            "finished_at": j.finished_at, "snapshot_id": j.snapshot_id}


def _new_snapshot_and_job(db: Session, repo: Repository, job_type: str, user: User, payload: dict) -> IndexingJob:
    s = get_settings()
    active = db.scalar(select(IndexingJob).where(IndexingJob.repository_id == repo.id,
                                                 IndexingJob.status.in_(["QUEUED", "RUNNING"])))
    if active:
        raise HTTPException(status.HTTP_409_CONFLICT, "An indexing job is already running for this repository")
    snap = RepositorySnapshot(repository_id=repo.id, branch=repo.branch, status="PENDING",
                              embedding_model=s.dense_embedding_model, sparse_model=s.sparse_embedding_model,
                              chunker_version=CHUNKER_VERSION)
    db.add(snap)
    db.flush()
    job = IndexingJob(repository_id=repo.id, snapshot_id=snap.id, job_type=job_type, status="QUEUED",
                      max_attempts=s.indexing_max_attempts, payload=payload, created_by=user.id)
    db.add(job)
    if not repo.active_snapshot_id:
        repo.status = "INDEXING"
    db.commit()
    return job


async def _save_upload(upload: UploadFile, dest: Path) -> int:
    limit = get_settings().max_upload_size_mb * 1024 * 1024
    size = 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as out:
        while True:
            block = await upload.read(1 << 20)
            if not block:
                break
            size += len(block)
            if size > limit:
                out.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(413,
                                    f"Archive exceeds the {get_settings().max_upload_size_mb} MB upload limit")
            out.write(block)
    return size


async def _stage_zip(repo_id: str, upload: UploadFile) -> dict:
    if not (upload.filename or "").lower().endswith(".zip"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only .zip archives are accepted")
    token = str(uuid.uuid4())
    staging = repo_root(repo_id) / "incoming"
    archive = staging / f"{token}.zip"
    await _save_upload(upload, archive)
    try:
        await run_in_threadpool(validate_zip_upload, archive)
        res = await run_in_threadpool(extract_zip, archive, incoming_dir(repo_id, token))
    except UnsafeArchiveError as exc:
        shutil.rmtree(incoming_dir(repo_id, token), ignore_errors=True)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    finally:
        archive.unlink(missing_ok=True)
    return {"incoming": token, "incoming_root": res.nested_root or "", "has_git": res.has_git,
            "skipped_symlinks": res.skipped_symlinks[:50], "extracted_files": res.file_count}


@router.post("/upload", status_code=202)
async def upload_repository(request: Request, workspace_id: str = Form(...), name: str = Form("", max_length=200),
                            external_processing_consent: bool = Form(False), include_lockfiles: bool = Form(False),
                            file: UploadFile = File(...), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_workspace(db, user, workspace_id, "member")
    if not external_processing_consent:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Indexing requires explicit consent to send repository content to the configured NVIDIA "
                            "model service (external_processing_consent=true).")
    repo = Repository(workspace_id=workspace_id, name=(name or Path(file.filename or "repository").stem)[:200],
                      source_kind="ZIP", storage_path="", created_by=user.id, external_processing_consent=True,
                      consent_at=utcnow(), import_options={"include_lockfiles": include_lockfiles})
    db.add(repo)
    db.commit()
    repo.storage_path = str(repo_root(repo.id))
    db.commit()
    try:
        staged = await _stage_zip(repo.id, file)
    except HTTPException:
        db.delete(repo)
        db.commit()
        delete_repository_storage(repo.id)
        raise
    repo.git_history_available = staged["has_git"]
    if not staged["has_git"]:
        repo.git_history_note = "The uploaded ZIP contains no .git directory, so Git history is unavailable."
    job = _new_snapshot_and_job(db, repo, "IMPORT_ZIP", user, staged)
    audit(db, user.id, "repository.upload", "repository", repo.id, request, {"files": staged["extracted_files"]})
    return {"repository": repo_out(db, repo), "job_id": job.id, "warnings":
            [f"Skipped symbolic link: {p}" for p in staged["skipped_symlinks"]]}


@router.get("/github/branches")
def github_branches(url: str = Query(..., max_length=300), credential_id: str | None = None,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    token = _user_token(db, user, credential_id)
    try:
        return list_remote_branches(url, token)
    except InvalidRepositoryURL as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except GitError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


def _user_token(db: Session, user: User, credential_id: str | None) -> str | None:
    if not credential_id:
        return None
    cred = db.get(IntegrationCredential, credential_id)
    if not cred or cred.user_id != user.id or cred.provider != "GITHUB":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Credential not found")
    return decrypt_secret(cred.encrypted_token)


@router.post("/connect-github", status_code=202)
def connect_github(body: GitHubConnectIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_workspace(db, user, body.workspace_id, "member")
    if not body.external_processing_consent:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Indexing requires explicit consent to send repository content to the configured NVIDIA "
                            "model service (external_processing_consent=true).")
    try:
        parsed = parse_repo_url(body.url)
        token = _user_token(db, user, body.credential_id)
        info = list_remote_branches(body.url, token)  # verifies accessibility
        branch = validate_branch(body.branch or info["default_branch"] or "main")
    except InvalidRepositoryURL as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except GitError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if branch not in {b["name"] for b in info["branches"]}:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Branch '{branch}' does not exist")
    repo = Repository(workspace_id=body.workspace_id, name=(body.name or parsed.repo)[:200],
                      source_kind="GITHUB_PRIVATE" if body.credential_id else "GITHUB_PUBLIC",
                      source_url=parsed.https_url, github_owner=parsed.owner, github_repo=parsed.repo, branch=branch,
                      storage_path="", created_by=user.id, credential_id=body.credential_id,
                      external_processing_consent=True, consent_at=utcnow(),
                      import_options={"import_github_issues": body.import_github_issues, "max_issues": body.max_issues,
                                      "exclude_patterns": body.exclude_patterns, "jira_project_key": body.jira_project_key})
    db.add(repo)
    db.commit()
    repo.storage_path = str(repo_root(repo.id))
    db.commit()
    depth = body.history_depth or get_settings().max_git_commits
    job = _new_snapshot_and_job(db, repo, "IMPORT_GITHUB", user, {"depth": depth})
    audit(db, user.id, "repository.connect_github", "repository", repo.id, request, {"host": parsed.host})
    return {"repository": repo_out(db, repo), "job_id": job.id}


@router.get("")
def list_repositories(workspace_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.database.models import WorkspaceMembership

    ws_ids = list(db.scalars(select(WorkspaceMembership.workspace_id).where(WorkspaceMembership.user_id == user.id)))
    if workspace_id:
        require_workspace(db, user, workspace_id)
        ws_ids = [workspace_id]
    repos = db.scalars(select(Repository).where(Repository.workspace_id.in_(ws_ids)).order_by(Repository.created_at.desc())).all()
    return [repo_out(db, r) for r in repos]


@router.get("/{repository_id}")
def get_repository(repository_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return repo_out(db, require_repository(db, user, repository_id))


@router.post("/{repository_id}/refresh", status_code=202)
async def refresh_repository(repository_id: str, request: Request, file: UploadFile | None = File(None),
                             reindex: bool = Form(False), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = require_repository(db, user, repository_id, "member")
    if repo.source_kind == "ZIP":
        if file is not None:
            staged = await _stage_zip(repo.id, file)
            repo.git_history_available = staged["has_git"] or repo.git_history_available
            job = _new_snapshot_and_job(db, repo, "REFRESH_ZIP", user, staged)
        else:
            job = _new_snapshot_and_job(db, repo, "REINDEX", user, {})
    else:
        job = _new_snapshot_and_job(db, repo, "REINDEX" if reindex else "REFRESH_GITHUB", user,
                                    {"depth": get_settings().max_git_commits})
    audit(db, user.id, "repository.refresh", "repository", repo.id, request)
    return {"repository": repo_out(db, repo), "job_id": job.id}


async def delete_repository_everywhere(app, repository_id: str) -> None:
    """Delete vectors (all collections used), checkpoints of its threads, rows and stored files."""
    with session_scope() as db:
        collections = list({c for c in db.scalars(select(RepositorySnapshot.collection_name)
                                                  .where(RepositorySnapshot.repository_id == repository_id)) if c})
        threads = list(db.scalars(select(Conversation.thread_id).where(Conversation.repository_id == repository_id)))
        db.execute(update_jobs_cancel(repository_id))
    if collections:
        await run_in_threadpool(delete_repository_points, collections, repository_id)
    cm = getattr(app.state, "checkpoints", None)
    for t in threads:
        if cm is not None:
            await cm.delete_thread(t)
    with session_scope() as db:
        for model in (DependencyEdge, Symbol, Chunk):
            db.execute(delete(model).where(model.repository_id == repository_id))
        commit_ids = select(Commit.id).where(Commit.repository_id == repository_id)
        db.execute(delete(CommitFileChange).where(CommitFileChange.commit_id.in_(commit_ids)))
        for model in (Commit, Issue, PullRequest):
            db.execute(delete(model).where(model.repository_id == repository_id))
        repo = db.get(Repository, repository_id)
        if repo:
            db.delete(repo)
    await run_in_threadpool(delete_repository_storage, repository_id)


def update_jobs_cancel(repository_id: str):
    from sqlalchemy import update

    return update(IndexingJob).where(IndexingJob.repository_id == repository_id,
                                     IndexingJob.status.in_(["QUEUED", "RUNNING"])).values(cancel_requested=True)


@router.delete("/{repository_id}", status_code=204)
async def delete_repository(repository_id: str, request: Request, user: User = Depends(get_current_user),
                            db: Session = Depends(get_db)):
    repo = require_repository(db, user, repository_id, "member")
    running = db.scalar(select(IndexingJob).where(IndexingJob.repository_id == repo.id, IndexingJob.status == "RUNNING"))
    if running:
        running.cancel_requested = True
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, "Indexing is running; cancellation was requested. Retry deletion shortly.")
    db.close()
    await delete_repository_everywhere(request.app, repository_id)
    with session_scope() as db2:
        audit(db2, user.id, "repository.delete", "repository", repository_id, request)


def _snapshot_for(db: Session, repo: Repository, snapshot_id: str | None) -> RepositorySnapshot:
    sid = snapshot_id or repo.active_snapshot_id
    snap = db.get(RepositorySnapshot, sid) if sid else None
    if not snap or snap.repository_id != repo.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Snapshot not found or repository not indexed yet")
    return snap


@router.get("/{repository_id}/tree")
def repository_tree(repository_id: str, snapshot_id: str | None = None, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    repo = require_repository(db, user, repository_id)
    snap = _snapshot_for(db, repo, snapshot_id)
    files = db.execute(select(RepositoryFile.path, RepositoryFile.language, RepositoryFile.category,
                              RepositoryFile.size_bytes, RepositoryFile.line_count, RepositoryFile.parse_status)
                       .where(RepositoryFile.snapshot_id == snap.id).order_by(RepositoryFile.path)).all()
    return {"snapshot_id": snap.id, "commit_sha": snap.commit_sha,
            "files": [{"path": p, "language": lang, "category": cat, "size": size, "lines": lines, "parse_status": ps}
                      for p, lang, cat, size, lines, ps in files]}


@router.get("/{repository_id}/file")
def repository_file(repository_id: str, path: str = Query(..., max_length=1000), snapshot_id: str | None = None,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = require_repository(db, user, repository_id)
    snap = _snapshot_for(db, repo, snapshot_id)
    if ".." in path.split("/") or path.startswith("/") or "\\" in path or "\x00" in path:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid path")
    f = db.scalar(select(RepositoryFile).where(RepositoryFile.snapshot_id == snap.id, RepositoryFile.path == path))
    if not f:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found in this snapshot")
    binary_doc = path.lower().endswith((".pdf", ".docx"))
    if binary_doc:
        chunks = db.scalars(select(Chunk).where(Chunk.snapshot_id == snap.id, Chunk.file_path == path)
                            .order_by(Chunk.segment_index)).all()
        content = "\n\n".join((f"[page {c.page_number}] " if c.page_number else "") + c.content for c in chunks)
    else:
        raw = read_blob(repo.id, f.content_hash)
        if raw is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "File content is no longer stored")
        content = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
        content, _ = redact_text(content)  # same line-preserving redaction as the index
    symbols = db.scalars(select(Symbol).where(Symbol.snapshot_id == snap.id, Symbol.file_path == path)
                         .order_by(Symbol.start_line)).all()
    sym_ids = [s.id for s in symbols]
    tests = []
    if sym_ids:
        rows = db.execute(select(Symbol.qualified_name, Symbol.file_path, Symbol.start_line).join(
            DependencyEdge, DependencyEdge.source_symbol_id == Symbol.id).where(
            DependencyEdge.snapshot_id == snap.id, DependencyEdge.relationship_type == "TESTS",
            DependencyEdge.target_symbol_id.in_(sym_ids)).distinct().limit(30)).all()
        tests = [{"qualified_name": q, "file_path": p, "start_line": ln} for q, p, ln in rows]
    commits = db.execute(select(Commit.sha, Commit.message, Commit.committed_at).join(
        CommitFileChange, CommitFileChange.commit_id == Commit.id).where(
        Commit.repository_id == repo.id, CommitFileChange.path == path).order_by(Commit.committed_at.desc()).limit(10)).all()
    analysis = f.analysis or {}
    return {
        "path": f.path, "snapshot_id": snap.id, "commit_sha": snap.commit_sha, "language": f.language,
        "category": f.category, "size": f.size_bytes, "line_count": f.line_count, "parse_status": f.parse_status,
        "parse_error": f.parse_error, "secrets_redacted": f.secrets_redacted, "content": content,
        "is_document_text": binary_doc,
        "source_url": (f"https://github.com/{repo.github_owner}/{repo.github_repo}/blob/{snap.commit_sha}/{path}"
                       if repo.github_owner and snap.commit_sha else None),
        "imports": [{"local": i["local"], "target": i["target"], "line": i["line"]} for i in analysis.get("imports", [])][:100],
        "symbols": [{"id": s.id, "name": s.name, "qualified_name": s.qualified_name, "symbol_type": s.symbol_type,
                     "start_line": s.start_line, "end_line": s.end_line} for s in symbols],
        "related_tests": tests,
        "commits": [{"sha": sha, "message": msg.splitlines()[0] if msg else "", "committed_at": at} for sha, msg, at in commits],
    }


@router.get("/{repository_id}/snapshots")
def list_snapshots(repository_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = require_repository(db, user, repository_id)
    snaps = db.scalars(select(RepositorySnapshot).where(RepositorySnapshot.repository_id == repo.id)
                       .order_by(RepositorySnapshot.created_at.desc())).all()
    return [{**snapshot_out(s), "active": s.id == repo.active_snapshot_id} for s in snaps]


@router.get("/{repository_id}/statistics")
def repository_statistics(repository_id: str, snapshot_id: str | None = None, user: User = Depends(get_current_user),
                          db: Session = Depends(get_db)):
    repo = require_repository(db, user, repository_id)
    snap = _snapshot_for(db, repo, snapshot_id)
    by_cat = dict(db.execute(select(RepositoryFile.category, func.count()).where(RepositoryFile.snapshot_id == snap.id)
                             .group_by(RepositoryFile.category)).all())
    by_lang = dict(db.execute(select(RepositoryFile.language, func.count()).where(RepositoryFile.snapshot_id == snap.id)
                              .group_by(RepositoryFile.language)).all())
    by_source = dict(db.execute(select(Chunk.source_type, func.count()).where(Chunk.snapshot_id == snap.id)
                                .group_by(Chunk.source_type)).all())
    by_symbol = dict(db.execute(select(Symbol.symbol_type, func.count()).where(Symbol.snapshot_id == snap.id)
                                .group_by(Symbol.symbol_type)).all())
    by_edge = dict(db.execute(select(DependencyEdge.resolution_status, func.count()).where(DependencyEdge.snapshot_id == snap.id)
                              .group_by(DependencyEdge.resolution_status)).all())
    issues = db.scalar(select(func.count()).select_from(Issue).where(Issue.repository_id == repo.id))
    prs = db.scalar(select(func.count()).select_from(PullRequest).where(PullRequest.repository_id == repo.id))
    return {"snapshot": snapshot_out(snap), "files_by_category": by_cat, "files_by_language": {k or "unknown": v for k, v in by_lang.items()},
            "chunks_by_source": by_source, "symbols_by_type": by_symbol, "edges_by_status": by_edge, "issues": issues,
            "pull_requests": prs, "index_stats": snap.stats}
