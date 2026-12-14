"""SQLite engine/session management.

Every connection enables foreign keys, WAL journaling (when configured) and a busy timeout.
Write transactions are kept short; callers must not hold a session open across network calls.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

_engine: Engine | None = None
_SessionLocal: sessionmaker | None = None


def _apply_pragmas(dbapi_conn, _record):
    s = get_settings()
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute(f"PRAGMA busy_timeout={int(s.sqlite_busy_timeout_ms)}")
    if s.sqlite_wal_enabled:
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
    cur.close()


def make_engine(url: str | None = None) -> Engine:
    s = get_settings()
    url = url or s.resolved_database_url
    eng = create_engine(
        url,
        connect_args={"check_same_thread": False, "timeout": s.sqlite_busy_timeout_ms / 1000},
        pool_pre_ping=True,
    )
    event.listen(eng, "connect", _apply_pragmas)
    return eng


def get_engine() -> Engine:
    global _engine, _SessionLocal
    if _engine is None:
        get_settings().ensure_directories()
        _engine = make_engine()
        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False, autoflush=False)
    return _engine


def set_engine(engine: Engine) -> None:
    """Used by tests to point the application at an isolated database."""
    global _engine, _SessionLocal
    _engine = engine
    _SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


def SessionLocal() -> Session:  # noqa: N802 - factory used like a class
    get_engine()
    assert _SessionLocal is not None
    return _SessionLocal()


@contextmanager
def session_scope() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
