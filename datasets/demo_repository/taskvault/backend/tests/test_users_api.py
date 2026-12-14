from .conftest import register_and_login


def test_admin_can_list_users(client, admin_headers):
    r = client.get("/api/users", headers=admin_headers)
    assert r.status_code == 200
    assert len(r.json()) == 1


def test_viewer_cannot_list_users(client, admin_headers):
    viewer = register_and_login(client, "viewer@example.com", "viewer-password-1")
    assert client.get("/api/users", headers=viewer).status_code == 403


def test_admin_can_change_role(client, admin_headers):
    register_and_login(client, "ed@example.com", "editor-password-1")
    r = client.put("/api/users/2/role", json={"role": "editor"}, headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["role"] == "editor"


def test_admin_cannot_change_own_role(client, admin_headers):
    r = client.put("/api/users/1/role", json={"role": "viewer"}, headers=admin_headers)
    assert r.status_code == 400
