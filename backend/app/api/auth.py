"""Authentication endpoints."""
from __future__ import annotations

import hmac
import re

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    audit,
    create_session,
    enforce_rate_limit,
    get_current_user,
    hash_password,
    revoke_session,
    verify_password,
)
from app.database.models import User, Workspace, WorkspaceMembership
from app.database.session import get_db

router = APIRouter(prefix="/api/auth", tags=["auth"])
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(min_length=10, max_length=256)
    display_name: str = Field(min_length=1, max_length=120)
    invite_code: str | None = Field(default=None, max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL.match(v):
            raise ValueError("Invalid email address")
        return v

    @field_validator("password")
    @classmethod
    def _pw(cls, v: str) -> str:
        if not (any(c.isalpha() for c in v) and any(c.isdigit() for c in v)):
            raise ValueError("Password must contain letters and digits")
        return v


class LoginIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=256)


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "display_name": u.display_name, "is_admin": u.is_admin,
            "created_at": u.created_at}


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    enforce_rate_limit(f"register:{request.client.host if request.client else '?'}", 10)
    settings = get_settings()
    if not settings.registration_enabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Registration is closed on this server")
    required = (settings.registration_invite_code or "").strip()
    if required and not hmac.compare_digest((body.invite_code or "").strip().encode(), required.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A valid invite code is required to register")
    if db.scalar(select(User).where(User.email == body.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    first = db.scalar(select(User).limit(1)) is None
    user = User(email=body.email, password_hash=hash_password(body.password), display_name=body.display_name.strip(),
                is_admin=first)
    db.add(user)
    db.flush()
    ws = Workspace(name=f"{body.display_name.strip()}'s workspace", owner_id=user.id)
    db.add(ws)
    db.flush()
    db.add(WorkspaceMembership(workspace_id=ws.id, user_id=user.id, role="owner"))
    db.commit()
    token = create_session(db, user)
    audit(db, user.id, "auth.register", "user", user.id, request)
    return {"access_token": token, "token_type": "bearer", "user": user_out(user), "default_workspace_id": ws.id}


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "?"
    enforce_rate_limit(f"login:{ip}:{body.email.strip().lower()}", 10)
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if not user or not verify_password(body.password, user.password_hash):
        audit(db, user.id if user else None, "auth.login_failed", "user", None, request)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    token = create_session(db, user)
    audit(db, user.id, "auth.login", "user", user.id, request)
    return {"access_token": token, "token_type": "bearer", "user": user_out(user)}


@router.post("/logout", status_code=204)
def logout(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    revoke_session(db, request.state.token)
    audit(db, user.id, "auth.logout", "user", user.id, request)


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return user_out(user)
