"""Test configuration: every test session uses an isolated temporary SQLite DB, checkpoint DB,
repository storage and Qdrant collection prefix. Deterministic tests never call NVIDIA; tests
marked ``live`` do (run with: pytest -m live) and are reported separately."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="codemind-tests-"))
os.environ.update({
    "APP_ENV": "test",
    "DATABASE_URL": f"sqlite:///{(_TMP / 'app.db').as_posix()}",
    "CHECKPOINT_DATABASE_PATH": str(_TMP / "checkpoints.db"),
    "REPOSITORY_STORAGE_PATH": str(_TMP / "repos"),
    "QDRANT_COLLECTION": "pytest_codemind",
    "API_RATE_LIMIT_PER_MINUTE": "10000",
    "CHAT_RATE_LIMIT_PER_MINUTE": "1000",
    "MAX_UPLOAD_SIZE_MB": "5",
    "MAX_EXTRACTED_SIZE_MB": "20",
})
os.environ.setdefault("APP_SECRET_KEY", "test-secret-key-for-unit-tests-only-0123456789")
os.environ.setdefault("NVIDIA_API_KEY", os.environ.get("NVIDIA_API_KEY", "") or "nvapi-test-placeholder-not-real")

import pytest  # noqa: E402

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()


def pytest_configure(config):
    config.addinivalue_line("markers", "live: calls the real NVIDIA API (requires NVIDIA_API_KEY)")
    config.addinivalue_line("markers", "qdrant: requires a running Qdrant server")


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def migrated_db():
    from app.database.migrate import upgrade_to_head

    upgrade_to_head()
    return get_settings().resolved_database_url


@pytest.fixture()
def db(migrated_db):
    from app.database.session import SessionLocal

    s = SessionLocal()
    yield s
    s.close()


def make_user_repo(db, email: str, *, consent: bool = True, snapshot_status: str = "READY"):
    """Create user + workspace + membership + repository + snapshot + conversation."""
    from app.core.security import hash_password
    from app.database.models import Conversation, Repository, RepositorySnapshot, User, Workspace, WorkspaceMembership
    from app.loaders.base import CHUNKER_VERSION
    from app.vectorstore.qdrant_client import collection_name

    s = get_settings()
    u = User(email=email, password_hash=hash_password("Password-1234"), display_name=email.split("@")[0])
    db.add(u)
    db.flush()
    ws = Workspace(name="ws", owner_id=u.id)
    db.add(ws)
    db.flush()
    db.add(WorkspaceMembership(workspace_id=ws.id, user_id=u.id, role="owner"))
    repo = Repository(workspace_id=ws.id, name="demo", source_kind="ZIP", storage_path="", created_by=u.id,
                      external_processing_consent=consent, git_history_available=True)
    db.add(repo)
    db.flush()
    snap = RepositorySnapshot(repository_id=repo.id, status=snapshot_status, embedding_model=s.dense_embedding_model,
                              embedding_dimensions=4, sparse_model=s.sparse_embedding_model,
                              collection_name=collection_name(s.dense_embedding_model, 4), chunker_version=CHUNKER_VERSION)
    db.add(snap)
    db.flush()
    repo.active_snapshot_id = snap.id
    repo.status = "READY"
    conv = Conversation(user_id=u.id, workspace_id=ws.id, repository_id=repo.id, snapshot_id=snap.id)
    db.add(conv)
    db.commit()
    return u, ws, repo, snap, conv
