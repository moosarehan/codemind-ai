"""Append-only audit log of security-relevant actions."""
import sqlite3
import time

from .database import transaction


def record_event(db: sqlite3.Connection, actor_id: int, action: str, target: str) -> None:
    with transaction(db):
        db.execute("INSERT INTO audit_events (actor_id, action, target, created_at) VALUES (?, ?, ?, ?)",
                   (actor_id, action, target, int(time.time())))


def recent_events(db: sqlite3.Connection, limit: int = 100) -> list[dict]:
    rows = db.execute("SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
