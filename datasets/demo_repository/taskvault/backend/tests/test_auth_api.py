from .conftest import register_and_login


def test_register_first_user_becomes_admin(client):
    r = client.post("/api/auth/register", json={"email": "first@example.com", "password": "long-enough-pass"})
    assert r.status_code == 201
    assert r.json()["role"] == "admin"
    r2 = client.post("/api/auth/register", json={"email": "second@example.com", "password": "long-enough-pass"})
    assert r2.json()["role"] == "viewer"


def test_duplicate_registration_conflicts(client):
    body = {"email": "dup@example.com", "password": "long-enough-pass"}
    client.post("/api/auth/register", json=body)
    assert client.post("/api/auth/register", json=body).status_code == 409


def test_login_with_wrong_password_fails(client):
    client.post("/api/auth/register", json={"email": "a@example.com", "password": "long-enough-pass"})
    r = client.post("/api/auth/login", json={"email": "a@example.com", "password": "nope-nope-nope"})
    assert r.status_code == 401


def test_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401


def test_login_and_me(client):
    headers = register_and_login(client)
    r = client.get("/api/auth/me", headers=headers)
    assert r.status_code == 200
    assert r.json()["email"] == "admin@example.com"


def test_logout_revokes_token(client):
    headers = register_and_login(client)
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_login_is_rate_limited(client):
    client.post("/api/auth/register", json={"email": "rl@example.com", "password": "long-enough-pass"})
    codes = [client.post("/api/auth/login", json={"email": "rl@example.com", "password": "bad-password-x"}).status_code
             for _ in range(7)]
    assert 429 in codes
