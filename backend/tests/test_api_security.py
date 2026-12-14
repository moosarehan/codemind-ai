"""API + security tests with FastAPI TestClient (isolated temp DB; no NVIDIA calls)."""
from __future__ import annotations

import io
import uuid
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.core.security import rate_limiter
from app.ingestion.git_importer import InvalidRepositoryURL, parse_repo_url, validate_branch


@pytest.fixture(scope="module")
def client(migrated_db):
    from app.main import app

    with TestClient(app) as c:
        yield c


def register(client, name="u"):
    rate_limiter.reset()  # registration is rate limited per IP (10/min); tests register many users
    email = f"{name}-{uuid.uuid4().hex[:6]}@example.com"
    r = client.post("/api/auth/register", json={"email": email, "password": "Password-12345", "display_name": name})
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["default_workspace_id"], email


def _zip_bytes(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for n, d in entries:
            zf.writestr(n, d)
    return buf.getvalue()


def _repo_with_ready_snapshot(db, workspace_id, user_id):
    from tests.conftest import make_user_repo  # noqa: F401 - reuse factory pieces
    from app.core.config import get_settings
    from app.database.models import Repository, RepositoryFile, RepositorySnapshot
    from app.loaders.base import CHUNKER_VERSION

    s = get_settings()
    repo = Repository(workspace_id=workspace_id, name="r", source_kind="ZIP", storage_path="", created_by=user_id,
                      external_processing_consent=True)
    db.add(repo)
    db.flush()
    snap = RepositorySnapshot(repository_id=repo.id, status="READY", embedding_model=s.dense_embedding_model,
                              sparse_model=s.sparse_embedding_model, chunker_version=CHUNKER_VERSION, collection_name="x")
    db.add(snap)
    db.flush()
    db.add(RepositoryFile(repository_id=repo.id, snapshot_id=snap.id, path="app/a.py", category="SOURCE_CODE",
                          content_hash="0" * 64, size_bytes=1, line_count=1))
    repo.active_snapshot_id = snap.id
    repo.status = "READY"
    db.commit()
    return repo.id, snap.id


def test_register_login_logout_me(client):
    h, _, email = register(client, "alice")
    assert client.get("/api/auth/me", headers=h).json()["email"] == email
    bad = client.post("/api/auth/login", json={"email": email, "password": "wrong-password-1"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "unauthorized"
    tok = client.post("/api/auth/login", json={"email": email, "password": "Password-12345"}).json()["access_token"]
    h2 = {"Authorization": f"Bearer {tok}"}
    assert client.post("/api/auth/logout", headers=h2).status_code == 204
    assert client.get("/api/auth/me", headers=h2).status_code == 401  # revoked server-side


def test_registration_validation(client):
    r = client.post("/api/auth/register", json={"email": "not-an-email", "password": "short", "display_name": ""})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_requires_authentication(client):
    for path in ("/api/workspaces", "/api/repositories", "/api/conversations"):
        assert client.get(path).status_code == 401


def test_workspace_and_repository_isolation(client, db):
    from app.database.models import User

    h_a, ws_a, email_a = register(client, "owner")
    h_b, ws_b, _ = register(client, "intruder")
    user_a = db.query(User).filter_by(email=email_a).one()
    repo_id, snap_id = _repo_with_ready_snapshot(db, ws_a, user_a.id)
    # owner can see; intruder gets 404 everywhere (no existence leak)
    assert client.get(f"/api/repositories/{repo_id}", headers=h_a).status_code == 200
    for path in (f"/api/repositories/{repo_id}", f"/api/repositories/{repo_id}/tree", f"/api/workspaces/{ws_a}",
                 f"/api/repositories/{repo_id}/file?path=app/a.py", f"/api/repositories/{repo_id}/symbols",
                 f"/api/repositories/{repo_id}/commits", f"/api/repositories/{repo_id}/snapshots"):
        assert client.get(path, headers=h_b).status_code == 404, path
    assert client.delete(f"/api/repositories/{repo_id}", headers=h_b).status_code == 404
    assert repo_id not in [r["id"] for r in client.get("/api/repositories", headers=h_b).json()]
    # intruder cannot start a conversation on someone else's repository
    assert client.post("/api/conversations", headers=h_b, json={"repository_id": repo_id}).status_code == 404
    # owner's thread is invisible to the intruder, including chat
    conv = client.post("/api/conversations", headers=h_a, json={"repository_id": repo_id}).json()
    tid = conv["thread_id"]
    assert client.get(f"/api/conversations/{tid}", headers=h_b).status_code == 404
    assert client.get(f"/api/conversations/{tid}/messages", headers=h_b).status_code == 404
    assert client.post("/api/chat", headers=h_b, json={"thread_id": tid, "message": "hi"}).status_code == 404
    # snapshot of another repository cannot be attached to a conversation
    other_repo, other_snap = _repo_with_ready_snapshot(db, ws_a, user_a.id)
    assert client.patch(f"/api/conversations/{tid}", headers=h_a, json={"snapshot_id": other_snap}).status_code == 400


@pytest.mark.parametrize("path", ["../../etc/passwd", "/etc/passwd", "app/../../x", "C:\\Windows\\win.ini", "app/%00a.py"])
def test_file_endpoint_path_traversal(client, db, path):
    from app.database.models import User

    h, ws, email = register(client, "pt")
    user = db.query(User).filter_by(email=email).one()
    repo_id, _ = _repo_with_ready_snapshot(db, ws, user.id)
    r = client.get(f"/api/repositories/{repo_id}/file", params={"path": path}, headers=h)
    assert r.status_code in (400, 404)


def test_upload_requires_consent_and_rejects_malicious_archives(client):
    h, ws, _ = register(client, "up")
    good = _zip_bytes([("p/a.py", b"x = 1")])
    r = client.post("/api/repositories/upload", headers=h, data={"workspace_id": ws, "external_processing_consent": "false"},
                    files={"file": ("a.zip", good, "application/zip")})
    assert r.status_code == 400 and "consent" in r.json()["error"]["message"].lower()
    evil = _zip_bytes([("p/a.py", b"x"), ("../../evil.py", b"pwned")])
    r = client.post("/api/repositories/upload", headers=h, data={"workspace_id": ws, "external_processing_consent": "true"},
                    files={"file": ("evil.zip", evil, "application/zip")})
    assert r.status_code == 400 and "traversal" in r.json()["error"]["message"].lower()
    r = client.post("/api/repositories/upload", headers=h, data={"workspace_id": ws, "external_processing_consent": "true"},
                    files={"file": ("x.zip", b"this is not a zip", "application/zip")})
    assert r.status_code == 400
    r = client.post("/api/repositories/upload", headers=h, data={"workspace_id": ws, "external_processing_consent": "true"},
                    files={"file": ("big.zip", b"PK\x03\x04" + b"0" * (6 * 1024 * 1024), "application/zip")})
    assert r.status_code == 413
    # uploading into someone else's workspace is refused
    h2, _, _ = register(client, "other")
    r = client.post("/api/repositories/upload", headers=h2, data={"workspace_id": ws, "external_processing_consent": "true"},
                    files={"file": ("a.zip", good, "application/zip")})
    assert r.status_code == 404


def test_valid_upload_creates_queued_job(client):
    h, ws, _ = register(client, "ok")
    r = client.post("/api/repositories/upload", headers=h, data={"workspace_id": ws, "external_processing_consent": "true"},
                    files={"file": ("proj.zip", _zip_bytes([("proj/app.py", b"def f():\n    return 1\n")]), "application/zip")})
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["repository"]["git_history_available"] is False
    job = client.get(f"/api/jobs/{body['job_id']}", headers=h).json()
    assert job["status"] == "QUEUED"
    cancel = client.post(f"/api/jobs/{body['job_id']}/cancel", headers=h).json()
    assert cancel["status"] == "CANCELLED"


@pytest.mark.parametrize("url", [
    "http://github.com/a/b", "file:///etc/passwd", "https://localhost/a/b", "https://169.254.169.254/latest/meta-data",
    "https://github.com.evil.com/a/b", "https://user:pass@github.com/a/b", "https://github.com:8443/a/b",
    "https://github.com/a/b/c", "https://github.com/a/b?x=1", "ssh://git@github.com/a/b", "https://github.com/../b",
    "https://github.com/-a/b",
])
def test_invalid_git_urls_rejected(url):
    with pytest.raises(InvalidRepositoryURL):
        parse_repo_url(url)


def test_valid_git_url_and_branch():
    p = parse_repo_url("https://github.com/pallets/flask.git")
    assert (p.owner, p.repo, p.https_url) == ("pallets", "flask", "https://github.com/pallets/flask.git")
    assert validate_branch("feature/x-1")
    for bad in ("-rf", "a..b", "x.lock", "a b", ""):
        with pytest.raises(InvalidRepositoryURL):
            validate_branch(bad)


def test_connect_github_ssrf_blocked_at_api(client):
    h, ws, _ = register(client, "gh")
    r = client.post("/api/repositories/connect-github", headers=h,
                    json={"workspace_id": ws, "url": "https://127.0.0.1/a/b", "external_processing_consent": True})
    assert r.status_code == 400


def test_security_headers_and_rate_limit(client, monkeypatch):
    r = client.get("/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY"
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "api_rate_limit_per_minute", 3)
    rate_limiter.reset()
    codes = [client.get("/api/workspaces").status_code for _ in range(5)]
    assert 429 in codes
    rate_limiter.reset()


def test_audit_log_has_no_sensitive_content(client, db):
    from app.database.models import AuditLog

    register(client, "audit")
    for row in db.query(AuditLog).all():
        blob = str(row.details or "") + str(row.action)
        assert "Password-12345" not in blob and "Bearer" not in blob


def test_registration_can_be_closed_or_require_an_invite_code(client, monkeypatch):
    """Public deployments can close registration or require an invite code; login is unaffected."""
    from app.core.config import get_settings
    rate_limiter.reset()
    s = get_settings()
    body = {"email": f"inv-{uuid.uuid4().hex[:8]}@example.com", "password": "invitepass123", "display_name": "Inv"}

    monkeypatch.setattr(s, "registration_enabled", False)
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 403 and "closed" in r.text.lower()

    monkeypatch.setattr(s, "registration_enabled", True)
    monkeypatch.setattr(s, "registration_invite_code", "demo-code-42")
    assert client.post("/api/auth/register", json=body).status_code == 403                       # missing code
    assert client.post("/api/auth/register", json={**body, "invite_code": "wrong"}).status_code == 403
    r = client.post("/api/auth/register", json={**body, "invite_code": " demo-code-42 "})
    assert r.status_code == 201, r.text

    monkeypatch.setattr(s, "registration_enabled", False)                                       # existing users can still sign in
    r = client.post("/api/auth/login", json={"email": body["email"], "password": body["password"]})
    assert r.status_code == 200
