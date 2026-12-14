import os

import pytest

os.environ.setdefault("TASKVAULT_SECRET_KEY", "test-signing-key-that-is-long-enough-123456")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TASKVAULT_STORAGE", str(tmp_path / "blobs"))
    app = create_app(str(tmp_path / "test.db"))
    with TestClient(app) as c:
        yield c


def register_and_login(client, email="admin@example.com", password="correct-horse-battery"):
    client.post("/api/auth/register", json={"email": email, "password": password})
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def admin_headers(client):
    return register_and_login(client)
