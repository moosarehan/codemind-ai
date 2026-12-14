"""File management: upload, listing, download and deletion with audit logging."""
import sqlite3
import uuid

from ..audit import record_event
from ..config import settings
from ..database import transaction
from ..models import StoredFile, User
from ..storage import delete_blob, open_blob, write_blob


class FileRejected(Exception):
    pass


def save_file(db: sqlite3.Connection, owner: User, filename: str, content: bytes, content_type: str) -> StoredFile:
    if len(content) > settings.max_upload_bytes:
        raise FileRejected("File exceeds the maximum upload size")
    if not filename.lower().endswith(settings.allowed_extensions):
        raise FileRejected("File type is not allowed")
    stored_name = f"{uuid.uuid4().hex}"
    write_blob(stored_name, content)
    with transaction(db):
        cur = db.execute(
            "INSERT INTO files (owner_id, filename, stored_name, size_bytes, content_type) VALUES (?, ?, ?, ?, ?)",
            (owner.id, filename, stored_name, len(content), content_type))
    return get_file(db, cur.lastrowid)


def get_file(db: sqlite3.Connection, file_id: int) -> StoredFile | None:
    row = db.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    return StoredFile.from_row(row) if row else None


def list_files(db: sqlite3.Connection, owner: User) -> list[StoredFile]:
    rows = db.execute("SELECT * FROM files WHERE owner_id = ? ORDER BY id DESC", (owner.id,)).fetchall()
    return [StoredFile.from_row(r) for r in rows]


def read_file(stored: StoredFile) -> bytes:
    with open_blob(stored.stored_name) as fh:
        return fh.read()


def delete_file(db: sqlite3.Connection, actor: User, stored: StoredFile) -> None:
    """Delete the database row and the blob, and record who deleted it."""
    with transaction(db):
        db.execute("DELETE FROM files WHERE id = ?", (stored.id,))
    delete_blob(stored.stored_name)
    record_event(db, actor.id, "file.deleted", f"file:{stored.id}")
