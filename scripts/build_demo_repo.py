"""Build the TaskVault demonstration repository (Dataset B) with a real, deterministic Git history.

Output:
    data/demo/taskvault/       git repository (18 commits, fixed dates/author -> stable SHAs)
    data/demo/taskvault.zip    ZIP of the repository *including* .git (so history is available on upload)

The final file contents live in datasets/demo_repository/taskvault/. Earlier versions of a few
files are derived here (e.g. validate_token without the expiry check before the fix for #3) so
that Git-history questions have real commits, diffs and linked issues to retrieve.

Usage:  backend\\.venv\\Scripts\\python.exe scripts\\build_demo_repo.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "datasets" / "demo_repository" / "taskvault"
OUT_DIR = ROOT / "data" / "demo"
REPO = OUT_DIR / "taskvault"

AUTHOR = ("Demo Developer", "demo.developer@example.com")


def final(path: str) -> str:
    return (SRC / path).read_text(encoding="utf-8")


# ---------------------------------------------------------------- earlier file versions
def security_v1() -> str:
    s = final("backend/app/security.py")
    s = s.replace('''    """Verify signature, issuer, revocation and expiry; return the payload.

    Expiry enforcement was added after issue #3 showed that expired tokens were still accepted.
    """''', '''    """Verify signature, issuer and revocation; return the payload."""''')
    s = s.replace('''    current = now if now is not None else time.time()
    if payload.get("exp", 0) <= current:
        raise TokenError("token expired")
    return payload''', "    return payload")
    return s


def test_security_v1() -> str:
    s = final("backend/tests/test_security.py")
    start = s.index("def test_expired_token_is_rejected")
    end = s.index("def test_revoked_token_is_rejected")
    return s[:start] + s[end:]


def config_v1() -> str:
    s = final("backend/app/config.py")
    return s.replace('''    # Access tokens are short-lived; see issue #5 for the reasoning behind 30 minutes.
    access_token_expire_minutes: int = int(os.environ.get("TASKVAULT_TOKEN_MINUTES", "30"))''',
                     '''    access_token_expire_minutes: int = int(os.environ.get("TASKVAULT_TOKEN_MINUTES", "60"))''')


def main_v1() -> str:
    s = final("backend/app/main.py")
    s = s.replace("from .ratelimit import SlidingWindowLimiter\n", "")
    s = s.replace("    app.state.login_limiter = SlidingWindowLimiter(settings.login_rate_limit_per_minute)\n", "")
    s = s.replace("from .routers import auth, files, users", "from .routers import auth")
    s = s.replace("    app.include_router(users.router)\n    app.include_router(files.router)\n", "")
    return s


def main_v2() -> str:
    s = main_v1()
    s = s.replace("from .routers import auth", "from .routers import auth, users")
    return s.replace("    app.include_router(auth.router)\n", "    app.include_router(auth.router)\n    app.include_router(users.router)\n")


def main_v3() -> str:
    s = final("backend/app/main.py")
    s = s.replace("from .ratelimit import SlidingWindowLimiter\n", "")
    return s.replace("    app.state.login_limiter = SlidingWindowLimiter(settings.login_rate_limit_per_minute)\n", "")


def auth_router_v1() -> str:
    s = final("backend/app/routers/auth.py")
    return s.replace('''    client = request.client.host if request.client else "unknown"
    if not request.app.state.login_limiter.allow(f"{client}:{payload.email.lower()}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many login attempts, try again later")
''', "")


def test_auth_v1() -> str:
    s = final("backend/tests/test_auth_api.py")
    return s[: s.index("def test_login_is_rate_limited")].rstrip() + "\n"


def file_service_v1() -> str:
    s = final("backend/app/services/file_service.py")
    s = s.replace("from ..audit import record_event\n", "")
    s = s.replace('''    """Delete the database row and the blob, and record who deleted it."""''', '''    """Delete the database row and the blob."""''')
    return s.replace('    record_event(db, actor.id, "file.deleted", f"file:{stored.id}")\n', "")


def users_router_v1() -> str:
    """Before RBAC (#2): any logged-in user could list users."""
    return '''"""User administration endpoints."""
from fastapi import APIRouter, Depends, HTTPException, status

from ..dependencies import get_current_user, get_db
from ..models import User
from ..schemas import UserOut
from ..services import user_service

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=list[UserOut])
def list_users(limit: int = 50, offset: int = 0, db=Depends(get_db), _: User = Depends(get_current_user)):
    return [UserOut(id=u.id, email=u.email, role=u.role, is_active=u.is_active)
            for u in user_service.list_users(db, min(limit, 200), offset)]


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, db=Depends(get_db), _: User = Depends(get_current_user)):
    user = user_service.get_user(db, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return UserOut(id=user.id, email=user.email, role=user.role, is_active=user.is_active)
'''


GITIGNORE = "__pycache__/\n*.pyc\n*.db\nstorage/\nnode_modules/\ndist/\n.env\n"


# ---------------------------------------------------------------- generated documents
def make_pdf(pages: list[list[str]]) -> bytes:
    """Minimal valid text PDF (Helvetica), one content stream per page."""
    objs: list[bytes] = []

    def esc(t: str) -> str:
        return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    page_ids, content_ids = [], []
    n_pages = len(pages)
    # object numbering: 1 catalog, 2 pages, 3 font, then (page, content) pairs
    for i in range(n_pages):
        page_ids.append(4 + 2 * i)
        content_ids.append(5 + 2 * i)
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] /Count {n_pages} >>".encode())
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for i, lines in enumerate(pages):
        ops = ["BT", "/F1 11 Tf", "14 TL", "72 760 Td"]
        for line in lines:
            size = 16 if line.startswith("# ") else 13 if line.startswith("## ") else 11
            text = line.lstrip("# ")
            ops.append(f"/F1 {size} Tf ({esc(text)}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                    f"/Contents {content_ids[i]} 0 R >>".encode())
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, o in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def requirements_pdf() -> bytes:
    p1 = [
        "# TaskVault Software Requirements Specification",
        "Version 1.2 - Product team",
        "",
        "## 1. Purpose",
        "TaskVault lets individuals store personal files securely in a web application.",
        "",
        "## 2. Functional requirements",
        "FR-1 Users can register with an email address and a password of at least 10 characters.",
        "FR-2 Users can log in and receive a bearer access token.",
        "FR-3 Users can log out; the token must stop working immediately.",
        "FR-4 Administrators can list users and change their roles.",
        "FR-5 Editors can upload files up to 10 MB of the allowed types.",
        "FR-6 Users can only download and delete their own files.",
        "FR-7 Deleting a file is recorded in an audit log.",
    ]
    p2 = [
        "## 3. Security requirements",
        "SR-1 Passwords must never be stored in plain text.",
        "SR-2 Access tokens must expire; the lifetime must not exceed 30 minutes.",
        "SR-3 After 10 consecutive failed logins the account must be locked for 15 minutes.",
        "SR-4 The login endpoint must be rate limited.",
        "SR-5 Roles: admin, editor, viewer with least privilege.",
        "",
        "## 4. Non-functional requirements",
        "NFR-1 The API must respond within 300 ms for 95 percent of requests.",
        "NFR-2 The system runs on a single server with SQLite.",
    ]
    return make_pdf([p1, p2])


def design_docx(path: Path) -> None:
    from docx import Document  # python-docx (installed with Docling)

    d = Document()
    d.add_heading("TaskVault Design Decisions", level=0)
    decisions = [
        ("ADR-1: SQLite with the standard library",
         "We use sqlite3 directly instead of an ORM to keep the dependency footprint small. All SQL lives in the "
         "service modules and the initial schema in backend/migrations/001_initial.sql."),
        ("ADR-2: Self-implemented signed tokens",
         "Access tokens use an HMAC-SHA256 JWT-compatible format implemented in backend/app/security.py rather than a "
         "third-party JWT library. Revocation uses an in-memory set of token ids, which is lost on restart."),
        ("ADR-3: Blob storage by random names",
         "Uploaded files are stored under random UUID names so user-provided file names can never influence "
         "filesystem paths."),
    ]
    for title, text in decisions:
        d.add_heading(title, level=1)
        d.add_paragraph(text)
    d.add_heading("Role permission matrix", level=1)
    table = d.add_table(rows=4, cols=4)
    rows = [("Role", "Read files", "Write/delete files", "Manage users"), ("admin", "yes", "yes", "yes"),
            ("editor", "yes", "yes", "no"), ("viewer", "yes", "no", "no")]
    for r, vals in enumerate(rows):
        for c, v in enumerate(vals):
            table.cell(r, c).text = v
    d.save(str(path))


# ---------------------------------------------------------------- commit plan
def plan():
    """(message, {path: content | callable | None(delete)}) in order. Dates are 1 day apart."""
    F = final
    return [
        ("Initial project skeleton (#1)", {"README.md": F("README.md"), ".gitignore": GITIGNORE,
                                           "backend/requirements.txt": F("backend/requirements.txt"),
                                           "backend/app/__init__.py": F("backend/app/__init__.py"),
                                           "backend/app/config.py": config_v1()}),
        ("Add SQLite database layer and domain models", {"backend/app/database.py": F("backend/app/database.py"),
                                                         "backend/app/models.py": F("backend/app/models.py"),
                                                         "backend/migrations/001_initial.sql": F("backend/migrations/001_initial.sql")}),
        ("Add password hashing and signed access tokens", {"backend/app/security.py": security_v1()}),
        ("Add registration, login and logout endpoints", {
            "backend/app/schemas.py": F("backend/app/schemas.py"),
            "backend/app/services/__init__.py": "", "backend/app/services/auth_service.py": F("backend/app/services/auth_service.py"),
            "backend/app/services/user_service.py": F("backend/app/services/user_service.py"),
            "backend/app/dependencies.py": F("backend/app/dependencies.py"),
            "backend/app/routers/__init__.py": "", "backend/app/routers/auth.py": auth_router_v1(),
            "backend/app/main.py": main_v1()}),
        ("Add user listing endpoints", {"backend/app/routers/users.py": users_router_v1(), "backend/app/main.py": main_v2()}),
        ("Introduce role-based access control for user management (#2)", {
            "backend/app/rbac.py": F("backend/app/rbac.py"), "backend/app/routers/users.py": F("backend/app/routers/users.py")}),
        ("Add file upload and management API", {
            "backend/app/storage.py": F("backend/app/storage.py"), "backend/app/services/file_service.py": file_service_v1(),
            "backend/app/routers/files.py": F("backend/app/routers/files.py"), "backend/app/main.py": main_v3()}),
        ("Add unit tests for password hashing and tokens", {"backend/tests/__init__.py": "",
                                                            "backend/tests/test_security.py": test_security_v1(),
                                                            "backend/tests/test_rbac.py": F("backend/tests/test_rbac.py")}),
        ("Add API integration tests", {"backend/tests/conftest.py": F("backend/tests/conftest.py"),
                                       "backend/tests/test_auth_api.py": test_auth_v1(),
                                       "backend/tests/test_users_api.py": F("backend/tests/test_users_api.py"),
                                       "backend/tests/test_files_api.py": F("backend/tests/test_files_api.py")}),
        ("Fix: reject expired access tokens in validate_token (fixes #3)\n\nvalidate_token() verified the signature but never "
         "compared the exp claim with the current time, so tokens never expired. It now raises TokenError('token expired') "
         "and the optional `now` argument makes the check testable. Adds a regression test.",
         {"backend/app/security.py": F("backend/app/security.py"), "backend/tests/test_security.py": F("backend/tests/test_security.py")}),
        ("Add architecture and API documentation", {"docs/ARCHITECTURE.md": F("docs/ARCHITECTURE.md"), "docs/API.md": F("docs/API.md")}),
        ("Add React login page and API client", {"frontend/package.json": F("frontend/package.json"),
                                                 "frontend/src/api/client.ts": F("frontend/src/api/client.ts"),
                                                 "frontend/src/hooks/useAuth.ts": F("frontend/src/hooks/useAuth.ts"),
                                                 "frontend/src/pages/LoginPage.tsx": F("frontend/src/pages/LoginPage.tsx")}),
        ("Add file manager page to the frontend", {"frontend/src/pages/FilesPage.tsx": F("frontend/src/pages/FilesPage.tsx"),
                                                   "frontend/src/components/FileList.tsx": F("frontend/src/components/FileList.tsx"),
                                                   "frontend/src/App.tsx": F("frontend/src/App.tsx")}),
        ("Reduce access token lifetime to 30 minutes (#5)\n\nFollow-up from the security review: tokens cannot be refreshed, "
         "so a shorter lifetime limits the damage of a leaked token.", {"backend/app/config.py": F("backend/app/config.py")}),
        ("Rate limit the login endpoint (#4)", {"backend/app/ratelimit.py": F("backend/app/ratelimit.py"),
                                                "backend/app/routers/auth.py": F("backend/app/routers/auth.py"),
                                                "backend/app/main.py": F("backend/app/main.py"),
                                                "backend/tests/test_auth_api.py": F("backend/tests/test_auth_api.py")}),
        ("Record file deletions in an audit log", {"backend/app/audit.py": F("backend/app/audit.py"),
                                                   "backend/app/services/file_service.py": F("backend/app/services/file_service.py")}),
        ("Add issue tracker export and changelog", {".codemind/issues.json": F(".codemind/issues.json"),
                                                    "CHANGELOG.md": F("CHANGELOG.md")}),
        ("Add requirements specification and design decisions", {"docs/requirements.pdf": requirements_pdf,
                                                                 "docs/design-decisions.docx": design_docx}),
    ]


def git(*args: str, env: dict | None = None) -> str:
    base = ["git", "-c", "core.autocrlf=false", "-c", "user.name=" + AUTHOR[0], "-c", "user.email=" + AUTHOR[1],
            "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main"]
    e = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, **(env or {})}
    return subprocess.run(base + list(args), cwd=REPO, env=e, check=True, capture_output=True, text=True).stdout


def build() -> None:
    if REPO.exists():
        shutil.rmtree(REPO, onerror=lambda f, p, _e: (os.chmod(p, 0o700), f(p)))
    REPO.mkdir(parents=True)
    git("init", "-q")
    for i, (msg, files) in enumerate(plan()):
        for rel, content in files.items():
            target = REPO / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if content is None:
                target.unlink()
            elif callable(content):
                if content is design_docx:
                    content(target)
                else:
                    target.write_bytes(content())
            else:
                target.write_text(content, encoding="utf-8", newline="\n")
        git("add", "-A")
        date = f"2026-01-{5 + i:02d}T10:00:00+00:00" if 5 + i <= 31 else f"2026-02-{5 + i - 31:02d}T10:00:00+00:00"
        git("commit", "-q", "-m", msg, env={"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date})
    git("checkout", "-q", "-B", "main")
    # sanity: working tree must equal the final dataset (except generated docs)
    for p in SRC.rglob("*"):
        if p.is_file():
            rel = p.relative_to(SRC).as_posix()
            got = (REPO / rel).read_text(encoding="utf-8")
            if got != p.read_text(encoding="utf-8"):
                raise SystemExit(f"final tree mismatch: {rel}")
    zpath = OUT_DIR / "taskvault.zip"
    if zpath.exists():
        zpath.unlink()
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(REPO.rglob("*")):
            if p.is_file():
                zf.write(p, f"taskvault/{p.relative_to(REPO).as_posix()}")
    count = git("rev-list", "--count", "HEAD").strip()
    head = git("rev-parse", "HEAD").strip()
    print(f"Built {REPO} with {count} commits (HEAD {head[:12]}); ZIP: {zpath}")


if __name__ == "__main__":
    sys.exit(build())
