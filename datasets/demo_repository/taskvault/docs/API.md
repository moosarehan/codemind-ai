# TaskVault REST API

All endpoints are under `/api`. Protected endpoints require `Authorization: Bearer <token>`.

## Auth

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/auth/register` | Create an account (`email`, `password` >= 10 chars) |
| POST | `/api/auth/login` | Returns `access_token`, `token_type`, `expires_in` |
| POST | `/api/auth/logout` | Revokes the current token |
| GET | `/api/auth/me` | Current user profile |

## Users (admin)

| Method | Path | Permission |
|--------|------|------------|
| GET | `/api/users` | `users:read` |
| GET | `/api/users/{id}` | `users:read` |
| PUT | `/api/users/{id}/role` | `users:manage` |
| DELETE | `/api/users/{id}` | `users:manage` (deactivates) |

## Files

| Method | Path | Permission |
|--------|------|------------|
| POST | `/api/files` | `files:write` (multipart `file`) |
| GET | `/api/files` | `files:read` |
| GET | `/api/files/{id}` | `files:read` (owner only) |
| DELETE | `/api/files/{id}` | `files:delete` (owner only) |

## Health

`GET /health` returns `{"status": "ok"}`.
