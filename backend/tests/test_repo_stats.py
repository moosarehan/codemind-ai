"""Repository statistics tool: counting questions are answered from the index, scoped to repository + snapshot."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.database.models import Commit, RepositoryFile, Symbol
from app.retrieval.hybrid import RetrievalScope
from app.retrieval.repo_stats import repository_statistics
from app.self_rag.nodes.planner import _STATS

from .conftest import make_user_repo


def _scope(repo, snap):
    return RetrievalScope(repo.workspace_id, repo.id, snap.id, snap.collection_name)


def _commit(repo, sha, author, day, msg):
    return Commit(repository_id=repo.id, sha=sha, author_name=author, committed_at=datetime(2026, 1, day, tzinfo=timezone.utc),
                  message=msg, parents=[])


@pytest.mark.parametrize("q", ["How many commits do we have?", "who contributed most to this repo?", "What is the number of files?",
                               "Which languages are used?", "When was the first commit?", "top contributors please"])
def test_counting_questions_trigger_the_tool(q):
    assert _STATS.search(q)


@pytest.mark.parametrize("q", ["Where is authentication implemented?", "Explain the login flow", "What does validate_token do?"])
def test_ordinary_questions_do_not(q):
    assert not _STATS.search(q)


def test_statistics_are_exact_and_snapshot_scoped(db):
    u, ws, repo, snap, conv = make_user_repo(db, "stats@example.com")
    snap.commit_sha = "c" * 40
    db.add_all([_commit(repo, "a" * 40, "Alice", 1, "init"), _commit(repo, "b" * 40, "Bob", 2, "feature"),
                _commit(repo, "c" * 40, "Alice", 3, "fix"),
                _commit(repo, "d" * 40, "Carol", 9, "after the snapshot")])  # newer than the snapshot head: excluded
    for i, (lang, cat) in enumerate([("python", "SOURCE_CODE"), ("python", "TEST"), ("markdown", "DOCUMENTATION")]):
        db.add(RepositoryFile(repository_id=repo.id, snapshot_id=snap.id, path=f"f{i}", language=lang, category=cat,
                              content_hash="h", size_bytes=1, line_count=10))
    db.add(Symbol(id="s1", repository_id=repo.id, snapshot_id=snap.id, file_path="f0", language="python", name="f",
                  qualified_name="m.f", symbol_type="function", start_line=1, end_line=2))
    db.commit()
    ev = repository_statistics(_scope(repo, snap))
    assert ev.source_type == "REPOSITORY_STATS" and ev.snapshot_id == snap.id and ev.citation_type() == "repository_statistics"
    assert "Commits indexed: 3 (full history)" in ev.content
    assert "Contributors (commit authors): 2. Commits per author: Alice 2, Bob 1" in ev.content and "Carol" not in ev.content
    assert "Indexed files: 3 (total 30 lines)" in ev.content and "python 2" in ev.content and "markdown 1" in ev.content
    assert "First indexed commit: aaaaaaaaaa on 2026-01-01" in ev.content and "Latest indexed commit: cccccccccc on 2026-01-03" in ev.content


def test_unavailable_history_is_stated_not_invented(db):
    u, ws, repo, snap, conv = make_user_repo(db, "stats2@example.com")
    repo.git_history_available = False
    db.commit()
    ev = repository_statistics(_scope(repo, snap))
    assert "Git history: NOT AVAILABLE" in ev.content and "Commits indexed" not in ev.content


def test_git_tools_disabled_omits_history(db):
    u, ws, repo, snap, conv = make_user_repo(db, "stats3@example.com")
    ev = repository_statistics(_scope(repo, snap), include_git=False)
    assert "Commits indexed" not in ev.content


def test_out_of_scope_snapshot_returns_nothing(db):
    u, ws, repo, snap, conv = make_user_repo(db, "stats4@example.com")
    _, _, other_repo, other_snap, _ = make_user_repo(db, "stats5@example.com")
    assert repository_statistics(RetrievalScope(repo.workspace_id, repo.id, other_snap.id, snap.collection_name)) is None
