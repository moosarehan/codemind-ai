"""User administration endpoints (admin only)."""
from fastapi import APIRouter, Depends, HTTPException, status

from ..dependencies import get_db
from ..models import User
from ..rbac import require_permission
from ..schemas import RoleUpdate, UserOut
from ..services import user_service

router = APIRouter(prefix="/api/users", tags=["users"])


def _out(u: User) -> UserOut:
    return UserOut(id=u.id, email=u.email, role=u.role, is_active=u.is_active)


@router.get("", response_model=list[UserOut])
def list_users(limit: int = 50, offset: int = 0, db=Depends(get_db), _: User = Depends(require_permission("users:read"))):
    return [_out(u) for u in user_service.list_users(db, min(limit, 200), offset)]


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, db=Depends(get_db), _: User = Depends(require_permission("users:read"))):
    user = user_service.get_user(db, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return _out(user)


@router.put("/{user_id}/role", response_model=UserOut)
def change_role(user_id: int, payload: RoleUpdate, db=Depends(get_db),
                admin: User = Depends(require_permission("users:manage"))):
    if user_id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Admins cannot change their own role")
    user = user_service.update_role(db, user_id, payload.role)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return _out(user)


@router.delete("/{user_id}", response_model=UserOut)
def deactivate(user_id: int, db=Depends(get_db), _: User = Depends(require_permission("users:manage"))):
    user = user_service.deactivate_user(db, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return _out(user)
