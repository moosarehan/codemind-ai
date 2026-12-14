"""Git history and issue retrieval tools (SQLite structured search + Qdrant hybrid on history/issue chunks)."""
from __future__ import annotations

import re

from sqlalchemy import or_, select

from app.database.models import Chunk, Commit, CommitFileChange, Issue, PullRequest
from app.database.session import session_scope
from app.ingestion.secret_scanner import redact_text
from app.integrations.model_provider import UsageTracker
from app.retrieval import hybrid
from app.retrieval.evidence import Evidence, chunk_to_evidence
from app.retrieval.hybrid import RetrievalScope

_SHA = re.compile(r"\b[0-9a-f]{7,40}\b")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{3,}")
_STOP = {"what", "when", "which", "where", "why", "change", "changed", "changes", "commit", "commits", "history", "function",
         "file", "this", "that", "with", "from", "into", "about", "were", "have", "been", "latest", "recent", "repository"}


def _commit_chunk(db, scope: RetrievalScope, sha: str, kind: str = "commit", path: str | None = None):
    q = select(Chunk).where(Chunk.snapshot_id == scope.snapshot_id, Chunk.source_type == "GIT_HISTORY",
                            Chunk.commit_sha == sha, Chunk.chunk_kind.in_(["commit"] if kind == "commit" else ["diff", "diff_hunk"]))
    if path:
        q = q.where(Chunk.file_path == path)
    return db.scalars(q.order_by(Chunk.segment_index)).all()


async def search_commits(scope: RetrievalScope, query: str, paths: list[str] | None = None, symbols: list[str] | None = None,
                         limit: int = 8, tracker: UsageTracker | None = None, run_id: str | None = None) -> list[Evidence]:
    out: list[Evidence] = []
    shas = _SHA.findall(query)
    terms = [w for w in _WORD.findall(query) if w.lower() not in _STOP][:6] + list(symbols or [])
    with session_scope() as db:
        # 1) explicit commit references
        for sha in shas[:3]:
            c = db.scalar(select(Commit).where(Commit.repository_id == scope.repository_id, Commit.sha.like(f"{sha}%")))
            if c:
                out += [chunk_to_evidence(ch, "git_sha_lookup", query=query) for ch in _commit_chunk(db, scope, c.sha)]
                out += [chunk_to_evidence(ch, "git_sha_lookup", query=query) for ch in _commit_chunk(db, scope, c.sha, "diff")][:3]
        # 2) commits touching the given paths
        for p in (paths or [])[:4]:
            rows = db.execute(select(Commit.sha).join(CommitFileChange, CommitFileChange.commit_id == Commit.id)
                              .where(Commit.repository_id == scope.repository_id,
                                     or_(CommitFileChange.path == p, CommitFileChange.old_path == p))
                              .order_by(Commit.committed_at.desc()).limit(5)).all()
            for (sha,) in rows:
                out += [chunk_to_evidence(ch, "git_path_history", query=query) for ch in _commit_chunk(db, scope, sha, "diff", p)][:2]
                out += [chunk_to_evidence(ch, "git_path_history", query=query) for ch in _commit_chunk(db, scope, sha)][:1]
        # 3) diffs mentioning a symbol name
        for t in (symbols or [])[:3]:
            rows = db.execute(select(Commit.sha, CommitFileChange.path).join(CommitFileChange, CommitFileChange.commit_id == Commit.id)
                              .where(Commit.repository_id == scope.repository_id, CommitFileChange.diff.like(f"%{t}%"))
                              .order_by(Commit.committed_at.desc()).limit(4)).all()
            for sha, p in rows:
                out += [chunk_to_evidence(ch, "git_diff_symbol", query=query) for ch in _commit_chunk(db, scope, sha, "diff", p)][:1]
                out += [chunk_to_evidence(ch, "git_diff_symbol", query=query) for ch in _commit_chunk(db, scope, sha)][:1]
        # 4) message keyword search
        if terms:
            conds = [Commit.message.like(f"%{t}%") for t in terms]
            rows = db.scalars(select(Commit).where(Commit.repository_id == scope.repository_id, or_(*conds))
                              .order_by(Commit.committed_at.desc()).limit(5)).all()
            for c in rows:
                out += [chunk_to_evidence(ch, "git_message_search", query=query) for ch in _commit_chunk(db, scope, c.sha)]
    # 5) semantic/lexical hybrid over history chunks
    out += await hybrid.search(query, scope, source_types=["GIT_HISTORY"], top_k=limit, tracker=tracker, run_id=run_id)
    return _dedupe(out)[: limit + 4]


def latest_commits(scope: RetrievalScope, n: int = 3) -> list[Evidence]:
    with session_scope() as db:
        rows = db.scalars(select(Commit).where(Commit.repository_id == scope.repository_id)
                          .order_by(Commit.committed_at.desc()).limit(n)).all()
        out = []
        for c in rows:
            out += [chunk_to_evidence(ch, "git_latest") for ch in _commit_chunk(db, scope, c.sha)]
            out += [chunk_to_evidence(ch, "git_latest") for ch in _commit_chunk(db, scope, c.sha, "diff")][:3]
    return out


def commit_diff(scope: RetrievalScope, sha: str, path: str | None = None) -> list[Evidence]:
    with session_scope() as db:
        c = db.scalar(select(Commit).where(Commit.repository_id == scope.repository_id, Commit.sha.like(f"{sha}%")))
        if not c:
            return []
        out = [chunk_to_evidence(ch, "git_diff") for ch in _commit_chunk(db, scope, c.sha, "diff", path)]
        if not out:  # diff not chunked (e.g. older than chunk window) - read from SQLite
            for f in c.changes:
                if path and f.path != path:
                    continue
                diff, _ = redact_text(f.diff or "")
                out.append(Evidence(source_type="GIT_HISTORY", retrieval_method="git_diff", content=diff[:8000],
                                    snapshot_id=scope.snapshot_id, file_path=f.path, commit_sha=c.sha, symbol=c.sha[:12],
                                    metadata={"chunk_kind": "diff"}))
        return out


async def search_issues(scope: RetrievalScope, query: str, limit: int = 6, tracker: UsageTracker | None = None,
                        run_id: str | None = None) -> list[Evidence]:
    out: list[Evidence] = []
    refs = re.findall(r"#\d+|[A-Z][A-Z0-9]+-\d+", query)
    terms = [w for w in _WORD.findall(query) if w.lower() not in _STOP][:6]
    with session_scope() as db:
        ids = set()
        for r in refs:
            for it in db.scalars(select(Issue).where(Issue.repository_id == scope.repository_id, Issue.external_id == r)):
                ids.add(("ISSUE", it.external_id))
        if terms:
            conds = [or_(Issue.title.like(f"%{t}%"), Issue.body.like(f"%{t}%")) for t in terms]
            for it in db.scalars(select(Issue).where(Issue.repository_id == scope.repository_id, or_(*conds)).limit(5)):
                ids.add(("ISSUE", it.external_id))
            pconds = [or_(PullRequest.title.like(f"%{t}%"), PullRequest.body.like(f"%{t}%")) for t in terms]
            for pr in db.scalars(select(PullRequest).where(PullRequest.repository_id == scope.repository_id, or_(*pconds)).limit(3)):
                ids.add(("PULL_REQUEST", f"PR #{pr.number}"))
        for st, ext in ids:
            for ch in db.scalars(select(Chunk).where(Chunk.snapshot_id == scope.snapshot_id, Chunk.source_type == st,
                                                     Chunk.symbol_name == ext)):
                out.append(chunk_to_evidence(ch, "issue_lookup", query=query))
    out += await hybrid.search(query, scope, source_types=["ISSUE", "PULL_REQUEST"], top_k=limit, tracker=tracker, run_id=run_id)
    return _dedupe(out)[:limit + 2]


def _dedupe(items: list[Evidence]) -> list[Evidence]:
    seen, out = set(), []
    for e in items:
        if e.dedupe_key in seen:
            continue
        seen.add(e.dedupe_key)
        out.append(e)
    return out
