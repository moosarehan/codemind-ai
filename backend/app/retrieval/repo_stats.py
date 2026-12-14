"""Repository statistics tool: aggregate facts for counting questions ("how many commits/files?",
"who contributed most?", "which languages?", "when was the first commit?").

Semantic retrieval cannot answer these: no single chunk contains a total. This read-only tool computes them from the
SQLite indexes for the authorized repository + snapshot and returns ONE evidence item, so the answer can cite it like
any other source. Commits are counted up to the snapshot's head commit (a conversation pinned to an older snapshot gets
that snapshot's numbers). Nothing is estimated: when history is truncated or unavailable, the evidence says so.
"""
from __future__ import annotations

from collections import Counter

from sqlalchemy import func, select

from app.database.models import Chunk, Commit, Issue, PullRequest, Repository, RepositoryFile, RepositorySnapshot, Symbol
from app.database.session import session_scope

from .evidence import Evidence
from .hybrid import RetrievalScope

TOP_N = 15


def _date(d) -> str:
    return d.date().isoformat() if d else "unknown"


def repository_statistics(scope: RetrievalScope, include_git: bool = True) -> Evidence | None:
    with session_scope() as db:
        repo = db.get(Repository, scope.repository_id)
        snap = db.get(RepositorySnapshot, scope.snapshot_id)
        if repo is None or snap is None or snap.repository_id != repo.id:
            return None  # never report on anything outside the authorized scope
        lines = [f"Repository statistics for '{repo.name}' at snapshot {snap.commit_sha[:10] if snap.commit_sha else snap.id[:8]}"
                 f" (computed from the CodeMind index, not estimated)."]

        # ---- files / languages / categories (current snapshot)
        files = db.execute(select(RepositoryFile.language, RepositoryFile.category, RepositoryFile.line_count)
                           .where(RepositoryFile.snapshot_id == snap.id)).all()
        langs = Counter((lang or "unknown") for lang, _, _ in files)
        cats = Counter(cat for _, cat, _ in files)
        total_lines = sum(n or 0 for _, _, n in files)
        lines.append(f"Indexed files: {len(files)} (total {total_lines} lines).")
        lines.append("Files by language: " + ", ".join(f"{k} {v}" for k, v in langs.most_common()) + ".")
        lines.append("Files by category: " + ", ".join(f"{k} {v}" for k, v in cats.most_common()) + ".")

        # ---- symbols / chunks
        sym = dict(db.execute(select(Symbol.symbol_type, func.count()).where(Symbol.snapshot_id == snap.id)
                              .group_by(Symbol.symbol_type)).all())
        tests = db.scalar(select(func.count()).select_from(Symbol).where(Symbol.snapshot_id == snap.id, Symbol.is_test.is_(True))) or 0
        lines.append(f"Symbols: {sum(sym.values())} (" + ", ".join(f"{k} {v}" for k, v in sorted(sym.items(), key=lambda x: -x[1]))
                     + f"); test symbols: {tests}.")
        n_chunks = db.scalar(select(func.count()).select_from(Chunk).where(Chunk.snapshot_id == snap.id)) or 0
        lines.append(f"Searchable chunks: {n_chunks}.")

        # ---- Git history
        if not include_git:
            lines.append("Git history statistics were not included (Git tools disabled for this run).")
        elif not repo.git_history_available:
            lines.append("Git history: NOT AVAILABLE for this repository (e.g. uploaded without a .git directory); "
                         "commit counts and contributors cannot be determined.")
        else:
            stmt = select(Commit.sha, Commit.author_name, Commit.committed_at, Commit.message).where(Commit.repository_id == repo.id)
            head = db.scalar(select(Commit.committed_at).where(Commit.repository_id == repo.id, Commit.sha == snap.commit_sha)) \
                if snap.commit_sha else None
            if head is not None:
                stmt = stmt.where(Commit.committed_at <= head)
            commits = db.execute(stmt.order_by(Commit.committed_at)).all()
            lines.append(f"Commits indexed: {len(commits)}"
                         + (" (history is TRUNCATED: older commits were not indexed, so the true total is higher)"
                            if snap.history_truncated else " (full history)") + ".")
            if repo.git_history_note:
                lines.append(f"History note: {repo.git_history_note}")
            if commits:
                first, last = commits[0], commits[-1]
                lines.append(f"First indexed commit: {first.sha[:10]} on {_date(first.committed_at)} - {first.message.splitlines()[0][:120]}")
                lines.append(f"Latest indexed commit: {last.sha[:10]} on {_date(last.committed_at)} - {last.message.splitlines()[0][:120]}")
                authors = Counter((a or "unknown") for _, a, _, _ in commits)
                lines.append(f"Contributors (commit authors): {len(authors)}. Commits per author: "
                             + ", ".join(f"{a} {n}" for a, n in authors.most_common(TOP_N))
                             + (" ..." if len(authors) > TOP_N else "") + ".")

        # ---- issues / PRs
        n_issues = db.scalar(select(func.count()).select_from(Issue).where(Issue.repository_id == repo.id)) or 0
        n_prs = db.scalar(select(func.count()).select_from(PullRequest).where(PullRequest.repository_id == repo.id)) or 0
        lines.append(f"Imported issues: {n_issues}; imported pull requests: {n_prs}.")

    return Evidence(source_type="REPOSITORY_STATS", retrieval_method="repository_statistics", content="\n".join(lines),
                    snapshot_id=scope.snapshot_id, commit_sha=None, score=1.0, rank=1,
                    metadata={"chunk_kind": "statistics", "tool": "repository_stats"})
