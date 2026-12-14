"""SQLite access layer for TaskVault (standard library sqlite3)."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .config import settings

SCHEMA_FILE = Path(__file__).resolve().parent.parent / "migrations" / "001_initial.sql"


def connect(path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or settings.database_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Create tables from the initial migration if they do not exist yet."""
    conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    conn.commit()


@contextmanager
def transaction(conn: sqlite3.Connection):
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
