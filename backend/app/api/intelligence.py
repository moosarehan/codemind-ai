"""Code intelligence endpoints: symbols, dependency graph/impact, commits, issues."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.repositories import _snapshot_for
from app.core.security import get_current_user, require_repository
from app.database.models import Commit, CommitFileChange, Issue, PullRequest, Symbol, User
from app.database.session import get_db
from app.ingestion.secret_scanner import redact_text
from app.intelligence import impact_analysis as ia

router = APIRouter(prefix="/api/repositories", tags=["code-intelligence"])


def sym_out(s: Symbol) -> dict:
    return {"id": s.id, "name": s.name, "qualified_name": s.qualified_name, "symbol_type": s.symbol_type,
            "file_path": s.file_path, "start_line": s.start_line, "end_line": s.end_line, "signature": s.signature,
            "language": s.language, "is_test": s.is_test}


@router.get("/{repository_id}/symbols")
def symbols(repository_id: str, q: str | None = Query(None, max_length=200), file_path: str | None = None,
            symbol_type: str | None = None, snapshot_id: str | None = None, limit: int = 50, offset: int = 0,
            user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = require_repository(db, user, repository_id)
    snap = _snapshot_for(db, repo, snapshot_id)
    limit = max(1, min(limit, 200))
    stmt = select(Symbol).where(Symbol.snapshot_id == snap.id)
    if q:
        like = f"%{q.replace('%', '').replace('_', r'\_')}%"
        stmt = stmt.where(or_(Symbol.name.like(like, escape="\\"), Symbol.qualified_name.like(like, escape="\\")))
    if file_path:
        stmt = stmt.where(Symbol.file_path == file_path)
    if symbol_type:
        stmt = stmt.where(Symbol.symbol_type == symbol_type)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(func.length(Symbol.name), Symbol.name).limit(limit).offset(offset)).all()
    return {"items": [sym_out(s) for s in rows], "total": total, "limit": limit, "offset": offset, "snapshot_id": snap.id}


@router.get("/{repository_id}/dependencies")
def dependencies(repository_id: str, symbol_id: str | None = None, depth: int = 1, snapshot_id: str | None = None,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = require_repository(db, user, repository_id)
    snap = _snapshot_for(db, repo, snapshot_id)
    if not symbol_id:
        # overview: module-level import graph (bounded)
        mods = db.scalars(select(Symbol).where(Symbol.snapshot_id == snap.id, Symbol.symbol_type == "module").limit(80)).all()
        ids = {m.id for m in mods}
        from app.database.models import DependencyEdge

        edges = db.scalars(select(DependencyEdge).where(DependencyEdge.snapshot_id == snap.id,
                                                        DependencyEdge.relationship_type == "IMPORTS",
                                                        DependencyEdge.source_symbol_id.in_(ids),
                                                        DependencyEdge.target_symbol_id.is_not(None)).limit(400)).all()
        target_syms = {e.target_symbol_id for e in edges}
        extra = db.scalars(select(Symbol).where(Symbol.id.in_(target_syms - ids))).all()
        # collapse imported symbols to their module for the overview
        mod_of = {s.id: s.id for s in mods}
        by_q = {m.qualified_name: m.id for m in mods}
        for s in extra:
            parent_mod = next((by_q[q] for q in sorted(by_q, key=len, reverse=True) if s.qualified_name.startswith(q + ".")), None)
            if parent_mod:
                mod_of[s.id] = parent_mod
        seen, out_edges = set(), []
        for e in edges:
            a, b = mod_of.get(e.source_symbol_id), mod_of.get(e.target_symbol_id)
            if a and b and a != b and (a, b) not in seen:
                seen.add((a, b))
                out_edges.append({"source_symbol_id": a, "target_symbol_id": b, "relationship_type": "IMPORTS",
                                  "resolution_status": e.resolution_status})
        return {"mode": "modules", "nodes": [sym_out(m) for m in mods], "edges": out_edges}
    s = db.get(Symbol, symbol_id)
    if not s or s.snapshot_id != snap.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Symbol not found in this snapshot")
    nb = ia.neighborhood(db, snap.id, s.id, depth=max(1, min(depth, 3)))
    return {"mode": "symbol", "symbol": sym_out(s), "nodes": nb["nodes"], "edges": nb["edges"], "truncated": nb["truncated"],
            "callers": ia.callers(db, snap.id, s.id), "callees": ia.callees(db, snap.id, s.id),
            "impact": ia.impact(db, snap.id, s.id, depth=3), "tests": ia.related_tests(db, snap.id, s.id)}


@router.get("/{repository_id}/commits")
def commits(repository_id: str, sha: str | None = Query(None, max_length=64), path: str | None = None,
            limit: int = 50, offset: int = 0, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = require_repository(db, user, repository_id)
    if sha:
        c = db.scalar(select(Commit).where(Commit.repository_id == repo.id, Commit.sha.like(f"{sha.lower()}%")))
        if not c:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Commit not found")
        related = db.scalars(select(Issue).where(Issue.repository_id == repo.id)).all()
        issues = [{"external_id": i.external_id, "title": i.title, "state": i.state, "url": i.url}
                  for i in related if i.external_id in (c.issue_refs or []) or c.sha in (i.linked_commits or [])]
        prs = [{"number": p.number, "title": p.title, "state": p.state, "url": p.url}
               for p in db.scalars(select(PullRequest).where(PullRequest.repository_id == repo.id)).all()
               if c.sha in (p.commits or [])]
        return {"sha": c.sha, "parents": c.parents, "author_name": c.author_name, "committed_at": c.committed_at,
                "message": c.message, "insertions": c.insertions, "deletions": c.deletions, "issue_refs": c.issue_refs,
                "files": [{"path": f.path, "old_path": f.old_path, "change_type": f.change_type, "additions": f.additions,
                           "deletions": f.deletions, "diff": redact_text(f.diff or "")[0]} for f in c.changes],
                "related_issues": issues, "related_pull_requests": prs,
                "url": f"https://github.com/{repo.github_owner}/{repo.github_repo}/commit/{c.sha}" if repo.github_owner else None}
    limit = max(1, min(limit, 200))
    stmt = select(Commit).where(Commit.repository_id == repo.id)
    if path:
        stmt = stmt.where(Commit.id.in_(select(CommitFileChange.commit_id).where(CommitFileChange.path == path)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Commit.committed_at.desc()).limit(limit).offset(offset)).all()
    return {"items": [{"sha": c.sha, "message": c.message.splitlines()[0] if c.message else "", "author_name": c.author_name,
                       "committed_at": c.committed_at, "insertions": c.insertions, "deletions": c.deletions,
                       "files_changed": len(c.changes), "issue_refs": c.issue_refs} for c in rows],
            "total": total, "limit": limit, "offset": offset, "history_available": repo.git_history_available,
            "history_note": repo.git_history_note}


@router.get("/{repository_id}/issues")
def issues(repository_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = require_repository(db, user, repository_id)
    iss = db.scalars(select(Issue).where(Issue.repository_id == repo.id).order_by(Issue.external_id)).all()
    prs = db.scalars(select(PullRequest).where(PullRequest.repository_id == repo.id).order_by(PullRequest.number)).all()
    return {"issues": [{"provider": i.provider, "external_id": i.external_id, "title": i.title, "state": i.state,
                        "labels": i.labels, "url": i.url, "body": redact_text(i.body or "")[0][:4000],
                        "linked_commits": i.linked_commits, "comments": i.comments} for i in iss],
            "pull_requests": [{"provider": p.provider, "number": p.number, "title": p.title, "state": p.state, "url": p.url,
                               "body": redact_text(p.body or "")[0][:4000], "merged_at": p.merged_at, "commits": p.commits,
                               "review_comments": p.review_comments} for p in prs]}
