"""Unit tests: classification, scanning/exclusions, ZIP extraction safety, secret redaction."""
from __future__ import annotations

import io
import stat
import zipfile
from pathlib import Path

import pytest

from app.ingestion.classifier import classify
from app.ingestion.scanner import RepositoryScanner
from app.ingestion.secret_scanner import REDACTED, is_sensitive_file, redact_text
from app.ingestion.zip_importer import SAFE_GIT_CONFIG, UnsafeArchiveError, extract_zip, validate_zip_upload


# ------------------------------------------------------------------ classification
@pytest.mark.parametrize("path,cat,lang", [
    ("app/main.py", "SOURCE_CODE", "python"),
    ("tests/test_auth.py", "TEST", "python"),
    ("src/components/Button.test.tsx", "TEST", "tsx"),
    ("src/App.tsx", "SOURCE_CODE", "tsx"),
    ("README.md", "DOCUMENTATION", "markdown"),
    ("docs/spec.pdf", "DOCUMENTATION", "pdf"),
    ("package.json", "CONFIGURATION", "json"),
    ("Dockerfile", "CONFIGURATION", "dockerfile"),
    ("docker-compose.yml", "CONFIGURATION", "yaml"),
    (".github/workflows/ci.yml", "CONFIGURATION", "yaml"),
    ("api/openapi.yaml", "API_SPECIFICATION", "yaml"),
    ("migrations/versions/001_init.py", "MIGRATION", "python"),
    ("db/schema.sql", "DATABASE_SCHEMA", "sql"),
    ("requirements.txt", "CONFIGURATION", "requirements"),
    ("src/Main.java", "SOURCE_CODE", "java"),
    ("LICENSE", "DOCUMENTATION", "text"),
])
def test_classify(path, cat, lang):
    assert classify(path) == (cat, lang)


def test_unsupported_file_is_skipped():
    assert classify("assets/logo.unknownext") == (None, None)


# ------------------------------------------------------------------ scanner
def _write(root: Path, rel: str, content: bytes | str = "x = 1\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(content.encode() if isinstance(content, str) else content)


def test_scanner_exclusions_and_gitignore(tmp_path):
    _write(tmp_path, "app/main.py")
    _write(tmp_path, "node_modules/lib/index.js")
    _write(tmp_path, ".venv/lib/x.py")
    _write(tmp_path, "dist/bundle.js")
    _write(tmp_path, "build/out.py")
    _write(tmp_path, ".env", "SECRET=1")
    _write(tmp_path, ".env.example", "SECRET=")
    _write(tmp_path, "keys/server.pem", "-----BEGIN PRIVATE KEY-----")
    _write(tmp_path, "package-lock.json", "{}")
    _write(tmp_path, "static/app.min.js", "var a=1;")
    _write(tmp_path, "img/logo.png", b"\x89PNG\x00\x00")
    _write(tmp_path, "data/blob.txt", b"abc\x00def")
    _write(tmp_path, "generated/api_pb2.py")
    _write(tmp_path, "logs/debug.log", "x")
    _write(tmp_path, "secret_dir/notes.md", "# hidden")
    _write(tmp_path, ".gitignore", "secret_dir/\n*.log\n!keep.log\n")
    _write(tmp_path, "keep.log", "kept")
    _write(tmp_path, ".git/config", "[core]")
    _write(tmp_path, ".vscode/settings.json", "{}")
    _write(tmp_path, ".vscode/launch.json", "{}")
    res = RepositoryScanner(tmp_path).scan()
    paths = {f.path for f in res.files}
    assert "app/main.py" in paths and ".env.example" in paths and ".vscode/launch.json" in paths
    for excluded in ("node_modules/lib/index.js", ".venv/lib/x.py", "dist/bundle.js", "build/out.py", ".env",
                     "keys/server.pem", "package-lock.json", "static/app.min.js", "img/logo.png", "data/blob.txt",
                     "generated/api_pb2.py", "logs/debug.log", "secret_dir/notes.md", ".git/config", ".vscode/settings.json"):
        assert excluded not in paths, excluded
    assert res.skipped.get("gitignored", 0) >= 2


def test_scanner_lockfiles_optional(tmp_path):
    _write(tmp_path, "package-lock.json", "{}")
    assert "package-lock.json" in {f.path for f in RepositoryScanner(tmp_path, include_lockfiles=True).scan().files}


def test_scanner_skips_symlinks(tmp_path):
    _write(tmp_path, "real.py")
    try:
        (tmp_path / "link.py").symlink_to(tmp_path / "real.py")
    except OSError:
        pytest.skip("symlinks not permitted on this system")
    paths = {f.path for f in RepositoryScanner(tmp_path).scan().files}
    assert "link.py" not in paths


def test_scanner_records_manifest_fields(tmp_path):
    _write(tmp_path, "a.py", "print(1)\n")
    f = RepositoryScanner(tmp_path).scan().files[0]
    assert f.category == "SOURCE_CODE" and f.language == "python" and len(f.content_hash) == 64 and f.size == 9


# ------------------------------------------------------------------ zip safety
def _zip(tmp_path: Path, entries: list[tuple[str, bytes]], symlink: str | None = None) -> Path:
    p = tmp_path / "upload.zip"
    with zipfile.ZipFile(p, "w") as zf:
        for name, data in entries:
            zf.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "/etc/passwd")
    return p


@pytest.mark.parametrize("evil", ["../evil.py", "a/../../evil.py", "/abs/evil.py", "C:/win/evil.py", "..\\evil.py"])
def test_zip_slip_rejected(tmp_path, evil):
    z = _zip(tmp_path, [("ok.py", b"x"), (evil, b"pwned")])
    with pytest.raises(UnsafeArchiveError):
        extract_zip(z, tmp_path / "out")
    assert not (tmp_path / "evil.py").exists()


def test_zip_symlinks_skipped(tmp_path):
    z = _zip(tmp_path, [("proj/a.py", b"x"), ("proj/b.py", b"y")], symlink="proj/link")
    res = extract_zip(z, tmp_path / "out")
    assert res.skipped_symlinks == ["proj/link"]
    assert not (res.root / "link").exists()


def test_zip_nested_root_detected(tmp_path):
    z = _zip(tmp_path, [("repo-main/src/a.py", b"x"), ("repo-main/README.md", b"# r")])
    res = extract_zip(z, tmp_path / "out")
    assert res.nested_root == "repo-main" and (res.root / "src" / "a.py").exists()


def test_zip_extracted_size_limit(tmp_path):
    big = b"0" * (21 * 1024 * 1024)  # MAX_EXTRACTED_SIZE_MB=20 in tests
    z = tmp_path / "big.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("a.txt", big)
    with pytest.raises(UnsafeArchiveError):
        extract_zip(z, tmp_path / "out")


def test_validate_rejects_non_zip(tmp_path):
    p = tmp_path / "fake.zip"
    p.write_bytes(b"not a zip at all")
    with pytest.raises(UnsafeArchiveError):
        validate_zip_upload(p)


def test_uploaded_git_dir_is_sanitized(tmp_path):
    z = _zip(tmp_path, [("r/.git/config", b"[core]\n\tfsmonitor = calc.exe\n"), ("r/.git/hooks/post-checkout", b"#!/bin/sh\nrm -rf /"),
                        ("r/.git/HEAD", b"ref: refs/heads/main\n"), ("r/a.py", b"x")])
    res = extract_zip(z, tmp_path / "out")
    assert res.has_git
    assert (res.root / ".git" / "config").read_text() == SAFE_GIT_CONFIG
    assert not (res.root / ".git" / "hooks").exists()


# ------------------------------------------------------------------ secrets
def test_redaction_preserves_lines():
    text = ("import os\n"
            'API_KEY = "sk-abcdefghijklmnopqrstuvwxyz123456"\n'
            "token = 'ghp_" + "a" * 36 + "'\n"
            "db = 'postgres://user:hunter2pass@host/db'\n"
            "-----BEGIN RSA PRIVATE KEY-----\nMIIEow\nabc\n-----END RSA PRIVATE KEY-----\n"
            'password = "changeme"\n'
            "NVIDIA_API_KEY=nvapi-" + "Z" * 40 + "\n")
    red, findings = redact_text(text)
    assert red.count("\n") == text.count("\n")
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in red and "ghp_aaaa" not in red and "hunter2pass" not in red
    assert "MIIEow" not in red and "nvapi-ZZZZ" not in red
    assert 'password = "changeme"' in red  # placeholder kept
    assert red.split("\n")[0] == "import os"
    assert REDACTED in red.split("\n")[1]
    assert {f.line for f in findings} >= {2, 3, 4, 5}


def test_sensitive_files():
    for p in (".env", "config/.env.production", "id_rsa", "certs/key.pem", "secrets.yaml", "credentials.json", ".npmrc"):
        assert is_sensitive_file(p), p
    for p in (".env.example", "environment.py", "src/key_utils.py"):
        assert not is_sensitive_file(p), p
