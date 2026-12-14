"""Role-based access control.

Each role maps to a set of permissions; route handlers declare the permission they need with
``require_permission`` which is used as a FastAPI dependency.
"""
from fastapi import Depends, HTTPException, status

from .dependencies import get_current_user
from .models import Role, User

PERMISSIONS: dict[Role, set[str]] = {
    Role.ADMIN: {"users:read", "users:manage", "files:read", "files:write", "files:delete"},
    Role.EDITOR: {"files:read", "files:write", "files:delete"},
    Role.VIEWER: {"files:read"},
}


def has_permission(user: User, permission: str) -> bool:
    return user.is_active and permission in PERMISSIONS.get(user.role, set())


def require_permission(permission: str):
    def checker(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user, permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission: {permission}")
        return user

    return checker
