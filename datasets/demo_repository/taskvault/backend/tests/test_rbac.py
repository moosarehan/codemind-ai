from app.models import Role, User
from app.rbac import PERMISSIONS, has_permission


def _user(role, active=True):
    return User(id=1, email="x@example.com", password_hash="", role=role, is_active=active)


def test_admin_has_all_permissions():
    assert PERMISSIONS[Role.ADMIN] >= PERMISSIONS[Role.EDITOR] >= PERMISSIONS[Role.VIEWER]


def test_viewer_cannot_delete_files():
    assert not has_permission(_user(Role.VIEWER), "files:delete")


def test_inactive_user_has_no_permissions():
    assert not has_permission(_user(Role.ADMIN, active=False), "files:read")
