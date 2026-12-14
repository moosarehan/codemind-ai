"""User management queries and commands."""
import sqlite3

from ..database import transaction
from ..models import Role, User


def get_user(db: sqlite3.Connection, user_id: int) -> User | None:
    row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return User.from_row(row) if row else None


def get_user_by_email(db: sqlite3.Connection, email: str) -> User | None:
    row = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    return User.from_row(row) if row else None


def count_users(db: sqlite3.Connection) -> int:
    return db.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def list_users(db: sqlite3.Connection, limit: int = 50, offset: int = 0) -> list[User]:
    rows = db.execute("SELECT * FROM users ORDER BY id LIMIT ? OFFSET ?", (limit, offset)).fetchall()
    return [User.from_row(r) for r in rows]


def update_role(db: sqlite3.Connection, user_id: int, role: Role) -> User | None:
    with transaction(db):
        db.execute("UPDATE users SET role = ? WHERE id = ?", (role.value, user_id))
    return get_user(db, user_id)


def deactivate_user(db: sqlite3.Connection, user_id: int) -> User | None:
    with transaction(db):
        db.execute("UPDATE users SET is_active = 0 WHERE id = ?", (user_id,))
    return get_user(db, user_id)
