from .conftest import register_and_login


def test_upload_list_download_delete(client, admin_headers):
    r = client.post("/api/files", files={"file": ("notes.txt", b"hello vault", "text/plain")}, headers=admin_headers)
    assert r.status_code == 201
    file_id = r.json()["id"]
    assert [f["id"] for f in client.get("/api/files", headers=admin_headers).json()] == [file_id]
    assert client.get(f"/api/files/{file_id}", headers=admin_headers).content == b"hello vault"
    assert client.delete(f"/api/files/{file_id}", headers=admin_headers).status_code == 204
    assert client.get(f"/api/files/{file_id}", headers=admin_headers).status_code == 404


def test_disallowed_extension_rejected(client, admin_headers):
    r = client.post("/api/files", files={"file": ("run.exe", b"MZ", "application/octet-stream")}, headers=admin_headers)
    assert r.status_code == 400


def test_viewer_cannot_upload(client, admin_headers):
    viewer = register_and_login(client, "v@example.com", "viewer-password-1")
    r = client.post("/api/files", files={"file": ("a.txt", b"x", "text/plain")}, headers=viewer)
    assert r.status_code == 403
