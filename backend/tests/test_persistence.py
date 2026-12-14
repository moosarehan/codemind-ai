"""SQLite persistence: migrations/FKs, concurrent writes, checkpoint recovery after restart,
repository deletion with Qdrant vector cleanup."""
from __future__ import annotations

import asyncio
import threading
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database.models import Chunk, JobEvent, IndexingJob
from app.database.session import session_scope

from .conftest import make_user_repo


def test_migrations_and_foreign_keys(db):
    assert db.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0002_fk_indexes"
    assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1
    db.add(Chunk(id=uuid.uuid4().hex, point_id=str(uuid.uuid4()), workspace_id="w", repository_id="missing-repo",
                 snapshot_id="missing-snap", source_type="SOURCE_CODE", chunk_kind="function", content="x", content_hash="h"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_concurrent_writes_succeed_with_busy_timeout(db):
    u, ws, repo, snap, conv = make_user_repo(db, f"cw-{uuid.uuid4().hex[:6]}@example.com")
    job = IndexingJob(repository_id=repo.id, snapshot_id=snap.id, job_type="REINDEX")
    db.add(job)
    db.commit()
    errors = []

    def writer(i):
        try:
            for k in range(25):
                with session_scope() as s:
                    s.add(JobEvent(job_id=job.id, stage="t", progress=k, message=f"{i}-{k}"))
        except Exception as exc:  # pragma: no cover - should not happen
            errors.append(exc)

    ts = [threading.Thread(target=writer, args=(i,)) for i in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors
    assert db.query(JobEvent).filter_by(job_id=job.id).count() == 150


def test_checkpoint_recovery_after_restart(tmp_path, db, monkeypatch):
    """Run a turn with a file-backed AsyncSqliteSaver, close it ('restart'), reopen, and resume."""
    from app.memory.checkpoint import CheckpointManager
    from app.self_rag.graph import compile_graph
    from app.self_rag.nodes import retrieval_decision as rd_mod
    from app.self_rag.nodes.base import Services
    from app.self_rag.state import initial_turn_state

    from .test_graph import DECIDE_NO, USEFUL, FakeLLM

    monkeypatch.setattr(rd_mod, "_symbol_checker", lambda sid: (lambda name: False))
    u, ws, repo, snap, conv = make_user_repo(db, f"ck-{uuid.uuid4().hex[:6]}@example.com")
    ids = dict(user_id=u.id, workspace_id=ws.id, repository_id=repo.id, repository_name="demo", snapshot_id=snap.id,
               collection=snap.collection_name, thread_id=conv.thread_id)
    path = str(tmp_path / "ckpt.db")

    async def turn(question, llm):
        cm = CheckpointManager(path)
        saver = await cm.open()
        g = compile_graph(saver)
        cfg = {"configurable": {"thread_id": conv.thread_id, "services": Services(llm=llm)}, "recursion_limit": 40}
        out = await g.ainvoke(initial_turn_state(question, max_retrieval=1, max_generation=1, max_seconds=60, **ids), cfg)
        await cm.close()
        return out

    llm1 = FakeLLM({"retrieval_decision": DECIDE_NO, "direct_generation": "Answer one.", "scope_and_usefulness_check": USEFUL})
    asyncio.run(turn("What is DI?", llm1))
    # --- "restart": brand new saver/graph objects over the same file
    seen_history = {}

    def ctx(msgs):
        seen_history["text"] = msgs[1]["content"]
        return {"standalone_question": "What is constructor injection in DI?", "is_follow_up": True}

    llm2 = FakeLLM({"contextualize_question": ctx, "retrieval_decision": DECIDE_NO, "direct_generation": "Answer two.",
                    "scope_and_usefulness_check": USEFUL})
    out = asyncio.run(turn("And constructor injection?", llm2))
    assert len(out["messages"]) == 4
    assert "What is DI?" in seen_history["text"] and "Answer one." in seen_history["text"]

    async def delete():
        cm = CheckpointManager(path)
        await cm.delete_thread(conv.thread_id)
        gone = not await cm.has_thread(conv.thread_id)
        await cm.close()
        return gone

    assert asyncio.run(delete())


@pytest.mark.qdrant
def test_repository_deletion_removes_vectors_and_rows(db, monkeypatch):
    from qdrant_client import models

    from app.api import repositories as repo_api
    from app.database.models import Repository
    from app.vectorstore.qdrant_client import DENSE, SPARSE, ensure_collection, get_qdrant, qdrant_healthy

    ok, msg = qdrant_healthy()
    if not ok:
        pytest.skip(msg)
    coll = "pytest_codemind_delete"
    if get_qdrant().collection_exists(coll):
        get_qdrant().delete_collection(coll)
    ensure_collection(coll, 4)
    u, ws, repo, snap, conv = make_user_repo(db, f"del-{uuid.uuid4().hex[:6]}@example.com")
    snap.collection_name = coll
    db.commit()
    repo_id = repo.id
    other = "other-repo-id"
    pts = [models.PointStruct(id=i + 1, vector={DENSE: [0.5, 0.5, 0.5, 0.5], SPARSE: models.SparseVector(indices=[1], values=[1.0])},
                              payload={"repository_id": repo.id if i < 3 else other, "snapshot_id": snap.id})
           for i in range(5)]
    get_qdrant().upsert(coll, pts, wait=True)

    class App:
        class state:
            checkpoints = None

    asyncio.run(repo_api.delete_repository_everywhere(App, repo.id))
    left = get_qdrant().scroll(coll, limit=10, with_payload=True)[0]
    assert {p.payload["repository_id"] for p in left} == {other}  # only the other repository's vectors remain
    db.expire_all()
    assert db.get(Repository, repo_id) is None
    get_qdrant().delete_collection(coll)
