# TaskVault Architecture

## Overview

TaskVault is split into a FastAPI backend (`backend/app`) and a React single-page frontend
(`frontend/src`). The backend owns all persistent state in a single SQLite database.

```
frontend (React) --HTTP/JSON--> FastAPI routers --> services --> sqlite3 / blob storage
```

## Backend layers

| Layer | Location | Responsibility |
|-------|----------|----------------|
| Routers | `backend/app/routers/` | HTTP endpoints, request validation, status codes |
| Dependencies | `backend/app/dependencies.py` | database handle and current-user resolution |
| RBAC | `backend/app/rbac.py` | role to permission mapping |
| Services | `backend/app/services/` | business logic for auth, users and files |
| Storage | `backend/app/storage.py` | blob files on the local filesystem |
| Database | `backend/app/database.py` | sqlite3 connection and schema initialisation |

## Authentication

1. `POST /api/auth/register` creates an account. The first account becomes an administrator.
2. `POST /api/auth/login` verifies the password and returns a signed bearer access token.
3. Every protected endpoint resolves the user through `get_current_user`, which validates the
   token signature, issuer, revocation status and expiry.

Passwords are hashed with **bcrypt** using a work factor of 12.

Access tokens expire after **60 minutes**. Logging out revokes the token immediately.

## Authorization (RBAC)

There are three roles:

- **admin** - manage users and roles, full file access
- **editor** - upload, read and delete files
- **viewer** - read files only

Permissions are checked with the `require_permission(...)` dependency on each route.

## File storage

Uploaded files are written to the directory configured by `TASKVAULT_STORAGE` under a random
UUID name; the original file name is only stored in the database. Uploads are limited to 10 MB
and to an allow-list of extensions. File deletions are recorded in the `audit_events` table.

## Rate limiting

The login endpoint allows 5 attempts per minute per client and email address.
