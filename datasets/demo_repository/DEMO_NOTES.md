# TaskVault demo repository (Dataset B) - notes for evaluators

These notes live **outside** the indexed repository (`taskvault/`) so the system cannot read them.

- Original code written for CodeMind AI: FastAPI backend, React/TypeScript frontend, SQLite (`sqlite3`),
  authentication (PBKDF2 + HMAC-signed tokens), user management, RBAC (admin/editor/viewer), file management,
  REST APIs, 22 passing pytest tests, architecture/API docs, a requirements PDF and a design-decisions DOCX.
- `scripts/build_demo_repo.py` builds a real Git repository with **18 commits** (fixed author/dates, so SHAs are
  reproducible; HEAD `89ba07e8880559e564368f0d600f1f393191977d`) and `data/demo/taskvault.zip` including `.git`.
- Issue records: `.codemind/issues.json` (local issue export: issues #1-#6, PR #7).

## Intentional discrepancies / traps

| # | Documentation says | Implementation | Where |
|---|---|---|---|
| 1 | Passwords hashed with **bcrypt**, work factor 12 (`docs/ARCHITECTURE.md`) | PBKDF2-HMAC-SHA256, 310 000 iterations | `backend/app/security.py` |
| 2 | Access tokens expire after **60 minutes** (`docs/ARCHITECTURE.md`) | 30 minutes (changed in commit for #5; docs not updated) | `backend/app/config.py` |
| 3 | SR-3: lock accounts after 10 failed logins (`docs/requirements.pdf`) | not implemented (only rate limiting) | - |
| 4 | Issue #6 asks for refresh tokens | not implemented (open) | - |

## History facts

- `validate_token` did not check expiry until "Fix: reject expired access tokens in validate_token (fixes #3)".
- RBAC added in "(#2)"; before it the users router only required login.
- Token lifetime 60 -> 30 minutes in "(#5)"; login rate limiting in "(#4)"; audit logging for deletions later.
