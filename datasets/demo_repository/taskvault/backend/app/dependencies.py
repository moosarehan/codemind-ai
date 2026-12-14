"""FastAPI dependencies shared by the routers."""
import sqlite3

from fastapi import Depends, Header, HTTPException, Request, status

from .models import User
from .security import TokenError, validate_token
from .services import user_service


def get_db(request: Request) -> sqlite3.Connection:
    return request.app.state.db


def get_current_user(authorization: str = Header(default=""), db: sqlite3.Connection = Depends(get_db)) -> User:
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")
    try:
        payload = validate_token(authorization[7:])
    except TokenError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    user = user_service.get_user(db, int(payload["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User is inactive or no longer exists")
    return user
