"""Whole-file reads for "explain <file>" questions and overview scoping."""
from __future__ import annotations

import pytest

from app.database.models import RepositoryFile
from app.ingestion.storage import store_blob
from app.retrieval.hybrid import RetrievalScope
from app.retrieval.symbol_search import read_file_segments
from app.self_rag.nodes.planner import _FILE_EXPLAIN, _OVERVIEW

from .conftest import make_user_repo


@pytest.mark.parametrize("q", ["explain the graph.py file", "what does streaming.py file do", "describe app/main.py",
                               "walk me through index.py"])
def test_file_explain_questions(q):
    assert _FILE_EXPLAIN.search(q)


@pytest.mark.parametrize("q", ["Explain the complete architecture.", "give me a high-level architecture", "what does this project do",
                               "how is the repository structured?"])
def test_overview_questions(q):
    assert _OVERVIEW.search(q)


@pytest.mark.parametrize("q", ["Where is authentication implemented?", "Which tests cover login?"])
def test_ordinary_questions_are_not_overview(q):
    assert not _OVERVIEW.search(q)


def _put_file(db, repo, snap, path, text, tmp_dir=None):
    import hashlib
    import tempfile
    from pathlib import Path
    h = hashlib.sha256(text.encode()).hexdigest()
    src = Path(tempfile.mkdtemp()) / "f"
    src.write_bytes(text.encode())
    store_blob(repo.id, h, src)
    db.add(RepositoryFile(repository_id=repo.id, snapshot_id=snap.id, path=path, language="python", category="SOURCE_CODE",
                          content_hash=h, size_bytes=len(text), line_count=text.count("\n") + 1))
    db.commit()


def test_whole_file_is_read_in_contiguous_bounded_segments(db):
    u, ws, repo, snap, conv = make_user_repo(db, "whole@example.com")
    text = "\n".join(f"line_{i:03d} = {'x' * 30}" for i in range(1, 358))  # 357 lines, like app/graph.py
    _put_file(db, repo, snap, "app/graph.py", text)
    segs = read_file_segments(RetrievalScope(repo.workspace_id, repo.id, snap.id, snap.collection_name), "app/graph.py")
    assert len(segs) > 1 and all(len(s.content) <= 2400 for s in segs)
    assert segs[0].start_line == 1 and segs[-1].end_line == 357
    for a, b in zip(segs, segs[1:]):
        assert b.start_line == a.end_line + 1  # contiguous, no gaps or overlaps
    assert "line_300" in "\n".join(s.content for s in segs)  # content past line 160 is included
    assert not any(s.metadata["truncated"] for s in segs)


def test_very_long_file_is_capped_and_marked_truncated(db):
    u, ws, repo, snap, conv = make_user_repo(db, "whole2@example.com")
    _put_file(db, repo, snap, "big.py", "\n".join(f"v{i} = {i}" for i in range(1, 1001)))
    segs = read_file_segments(RetrievalScope(repo.workspace_id, repo.id, snap.id, snap.collection_name), "big.py")
    assert segs[-1].end_line == 600 and segs[-1].metadata["truncated"] is True


def test_other_repository_file_is_not_readable(db):
    u, ws, repo, snap, conv = make_user_repo(db, "whole3@example.com")
    _, _, other, other_snap, _ = make_user_repo(db, "whole4@example.com")
    _put_file(db, other, other_snap, "secret.py", "x = 1")
    assert read_file_segments(RetrievalScope(repo.workspace_id, repo.id, other_snap.id, snap.collection_name), "secret.py") == []
