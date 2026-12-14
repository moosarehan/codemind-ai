"""Authentication endpoints."""
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from ..dependencies import get_current_user, get_db
from ..models import User
from ..schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut
from ..security import TokenError
from ..services.auth_service import AuthError, login_user, logout_user, register_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=201)
def register(payload: RegisterRequest, db=Depends(get_db)):
    try:
        user = register_user(db, payload.email, payload.password)
    except AuthError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return UserOut(id=user.id, email=user.email, role=user.role, is_active=user.is_active)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db=Depends(get_db)):
    client = request.client.host if request.client else "unknown"
    if not request.app.state.login_limiter.allow(f"{client}:{payload.email.lower()}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many login attempts, try again later")
    try:
        return login_user(db, payload.email, payload.password)
    except AuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


@router.post("/logout", status_code=204)
def logout(authorization: str = Header(default=""), user: User = Depends(get_current_user)):
    try:
        logout_user(authorization[7:])
    except TokenError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut(id=user.id, email=user.email, role=user.role, is_active=user.is_active)
