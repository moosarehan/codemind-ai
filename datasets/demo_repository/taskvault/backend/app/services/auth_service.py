"""Authentication use cases: registration, login and logout."""
import sqlite3

from ..config import settings
from ..database import transaction
from ..models import Role, User
from ..security import create_access_token, hash_password, revoke_token, validate_token, verify_password
from . import user_service


class AuthError(Exception):
    pass


def register_user(db: sqlite3.Connection, email: str, password: str) -> User:
    """Create a new account. The very first account becomes an admin; later accounts are viewers."""
    email = email.strip().lower()
    if user_service.get_user_by_email(db, email) is not None:
        raise AuthError("An account with this email already exists")
    role = Role.ADMIN if user_service.count_users(db) == 0 else Role.VIEWER
    with transaction(db):
        cur = db.execute("INSERT INTO users (email, password_hash, role, is_active) VALUES (?, ?, ?, 1)",
                         (email, hash_password(password), role.value))
    return user_service.get_user(db, cur.lastrowid)


def login_user(db: sqlite3.Connection, email: str, password: str) -> dict:
    """Check credentials and issue an access token."""
    user = user_service.get_user_by_email(db, email.strip().lower())
    if user is None or not verify_password(password, user.password_hash):
        raise AuthError("Invalid email or password")
    if not user.is_active:
        raise AuthError("Account is deactivated")
    token = create_access_token(user.id, user.role.value)
    return {"access_token": token, "token_type": "bearer", "expires_in": settings.access_token_expire_minutes * 60}


def logout_user(token: str) -> None:
    """Revoke the presented token so it cannot be used again before it expires."""
    payload = validate_token(token)
    revoke_token(payload["jti"])
