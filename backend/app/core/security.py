"""Authentication, authorization helpers, credential encryption and rate limiting.

* Passwords: Argon2id via argon2-cffi.
* Sessions: opaque random bearer tokens; only their SHA-256 hash is stored, so a database leak
  does not reveal usable tokens. Logout revokes the session server-side.
* Integration tokens (GitHub/Jira): encrypted with Fernet using a key derived from APP_SECRET_KEY.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from threading import Lock

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import (
    AuditLog,
    AuthSession,
    Conversation,
    Repository,
    User,
    Workspace,
    WorkspaceMembership,
)
from app.database.session import get_db

_ph = PasswordHasher()


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    s = get_settings()
    db.add(AuthSession(user_id=user.id, token_hash=_token_hash(token),
                       expires_at=datetime.now(timezone.utc) + timedelta(hours=s.session_ttl_hours)))
    db.commit()
    return token


def revoke_session(db: Session, token: str) -> None:
    sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
    if sess and sess.revoked_at is None:
        sess.revoked_at = datetime.now(timezone.utc)
        db.commit()


def _bearer(request: Request) -> str | None:
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return None


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = _bearer(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required",
                            headers={"WWW-Authenticate": "Bearer"})
    sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
    now = datetime.now(timezone.utc)
    if not sess or sess.revoked_at is not None or _aware(sess.expires_at) < now:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired session",
                            headers={"WWW-Authenticate": "Bearer"})
    user = db.get(User, sess.user_id)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid session")
    request.state.user_id = user.id
    request.state.token = token
    return user


# ------------------------------------------------------------------ authorization
ROLE_RANK = {"viewer": 0, "member": 1, "owner": 2}


def workspace_role(db: Session, user_id: str, workspace_id: str) -> str | None:
    m = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id, WorkspaceMembership.user_id == user_id))
    return m.role if m else None


def require_workspace(db: Session, user: User, workspace_id: str, min_role: str = "viewer") -> Workspace:
    ws = db.get(Workspace, workspace_id)
    role = workspace_role(db, user.id, workspace_id) if ws else None
    # Return 404 for both missing and unauthorized to avoid leaking existence.
    if not ws or role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found")
    if ROLE_RANK[role] < ROLE_RANK[min_role]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient workspace permissions")
    return ws


def require_repository(db: Session, user: User, repository_id: str, min_role: str = "viewer") -> Repository:
    repo = db.get(Repository, repository_id)
    if not repo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Repository not found")
    role = workspace_role(db, user.id, repo.workspace_id)
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Repository not found")
    if ROLE_RANK[role] < ROLE_RANK[min_role]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient repository permissions")
    return repo


def require_conversation(db: Session, user: User, thread_id: str) -> Conversation:
    conv = db.scalar(select(Conversation).where(Conversation.thread_id == thread_id))
    if not conv or conv.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    # Membership may have been revoked since the conversation was created.
    if workspace_role(db, user.id, conv.workspace_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conv


# ------------------------------------------------------------------ audit
def audit(db: Session, user_id: str | None, action: str, resource_type: str | None = None,
          resource_id: str | None = None, request: Request | None = None, details: dict | None = None) -> None:
    """Record an audit event. Never include file contents, prompts, answers or credentials."""
    ip = request.client.host if request and request.client else None
    db.add(AuditLog(user_id=user_id, action=action, resource_type=resource_type,
                    resource_id=resource_id, ip=ip, details=details))
    db.commit()


# ------------------------------------------------------------------ encryption
def _fernet():
    from cryptography.fernet import Fernet

    secret = get_settings().app_secret_key
    if not secret or len(secret) < 32:
        raise RuntimeError("APP_SECRET_KEY must be configured (>= 32 chars) to store integration tokens")
    key = base64.urlsafe_b64encode(hashlib.sha256(("codemind-token-key:" + secret).encode()).digest())
    return Fernet(key)


def encrypt_secret(value: str) -> bytes:
    return _fernet().encrypt(value.encode())


def decrypt_secret(value: bytes) -> str:
    return _fernet().decrypt(value).decode()


# ------------------------------------------------------------------ rate limiting
class RateLimiter:
    """In-process sliding-window limiter keyed by user or client IP."""

    def __init__(self):
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str, limit: int, window: float = 60.0) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = RateLimiter()


def enforce_rate_limit(key: str, limit: int) -> None:
    if not rate_limiter.check(key, limit):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Rate limit exceeded; please slow down",
                            headers={"Retry-After": "60"})


def chat_rate_limit(user: User = Depends(get_current_user)) -> User:
    enforce_rate_limit(f"chat:{user.id}", get_settings().chat_rate_limit_per_minute)
    return user
