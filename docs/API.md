# CodeMind AI REST API

Interactive OpenAPI documentation is served by FastAPI at **http://127.0.0.1:8000/docs** (schema:
`/openapi.json`). All `/api/*` endpoints except register/login require `Authorization: Bearer <token>`.

Errors use one shape: `{"error": {"code": "not_found", "message": "...", "details": ...}}`.
Codes: `bad_request`, `unauthorized`, `forbidden`, `not_found` (also returned for resources you are not allowed to
see), `conflict`, `payload_too_large`, `validation_error`, `rate_limited`, `internal_error`.
List endpoints accept `limit` (max 200) and `offset` and return `{items, total, limit, offset}`.

## Authentication
| Method | Path | Notes |
|---|---|---|
| POST | `/api/auth/register` | `{email, password (>=10, letters+digits), display_name}` -> token + default workspace |
| POST | `/api/auth/login` | `{email, password}` -> `{access_token, user}` (rate limited) |
| POST | `/api/auth/logout` | revokes the session server-side |
| GET | `/api/auth/me` | current user |

## Workspaces
`GET /api/workspaces`, `POST /api/workspaces {name}`, `GET /api/workspaces/{id}`, `DELETE /api/workspaces/{id}`
(owner only; deletes repositories, vectors, checkpoints).

## Repositories
| Method | Path | Notes |
|---|---|---|
| POST | `/api/repositories/upload` | multipart: `workspace_id`, `file` (.zip), `name?`, `external_processing_consent=true` (required), `include_lockfiles?` -> `202 {repository, job_id}` |
| GET | `/api/repositories/github/branches?url=&credential_id=` | verifies access, lists branches |
| POST | `/api/repositories/connect-github` | `{workspace_id, url, branch?, credential_id?, external_processing_consent: true, import_github_issues, max_issues, history_depth?, exclude_patterns[], jira_project_key?}` |
| GET | `/api/repositories?workspace_id=` | list |
| GET | `/api/repositories/{id}` | incl. active snapshot, latest job, `reindex_required` |
| POST | `/api/repositories/{id}/refresh` | Git: fetch + incremental re-index; ZIP: multipart `file` (new archive) or none (re-index); `reindex=true` forces a rebuild |
| DELETE | `/api/repositories/{id}` | removes Qdrant points (all collections), checkpoints, rows, stored files |
| GET | `/api/repositories/{id}/tree?snapshot_id=` | file manifest |
| GET | `/api/repositories/{id}/file?path=&snapshot_id=` | redacted content of the file *as of that snapshot*, symbols, imports, related tests, commits |
| GET | `/api/repositories/{id}/snapshots` | all snapshots (`active` flag) |
| GET | `/api/repositories/{id}/statistics` | counts by category/language/source/symbol type/edge status |

## Indexing jobs
`GET /api/jobs/{id}` (status, stage, progress, stats, events) · `GET /api/jobs/{id}/events` (**SSE**: `progress`,
`status`, `done`) · `POST /api/jobs/{id}/cancel`.

## Conversations
`POST /api/conversations {repository_id, title?, snapshot_id?}` (pinned to the active snapshot by default) ·
`GET /api/conversations?repository_id=` · `GET /api/conversations/{thread_id}` ·
`PATCH /api/conversations/{thread_id} {title?, snapshot_id?}` (snapshot switch inserts a visible transition message) ·
`DELETE /api/conversations/{thread_id}` (also deletes LangGraph checkpoints) · `GET /api/conversations/{thread_id}/messages`
(messages with citations and reflection summaries).

## Chat
| Method | Path | Notes |
|---|---|---|
| POST | `/api/chat` | `{thread_id, message}` -> `{answer, citations[], status, limitations[], report, message_id}` |
| POST | `/api/chat/stream` | **SSE**: `start`, `node_start`, `node_end` (reflection status + summary), then `final` (validated answer) or `error`. Drafts are never streamed. |
| GET | `/api/reflection/{message_id}` | full reflection report (route, events, grades, claims, usage, latency) |
| GET | `/api/graph/structure` | nodes and conditional edges of the LangGraph workflow |

Citation object: `{number, evidence_id, source_type, citation_type, label, file_path, start_line, end_line,
page_number, commit_sha, url, chunk_id, snapshot_id, snippet}`. GitHub URLs are pinned to the indexed commit SHA.

## Code intelligence
`GET /api/repositories/{id}/symbols?q=&file_path=&symbol_type=` ·
`GET /api/repositories/{id}/dependencies?symbol_id=&depth=` (no symbol: module import overview; with symbol:
neighbourhood graph + callers + callees + impact {confirmed, potential, exposed_routes, affected_files} + tests) ·
`GET /api/repositories/{id}/commits?sha=&path=` (list or detail with diffs + related issues/PRs) ·
`GET /api/repositories/{id}/issues`.

## Integrations
`GET /api/integrations` · `POST /api/integrations/github/token {token}` (fine-grained read-only token, validated,
encrypted) · `GET /api/integrations/github/oauth/start` + callback (requires `GITHUB_CLIENT_ID/SECRET`) ·
`DELETE /api/integrations/{credential_id}`.

## System
`GET /health` · `GET /ready` (SQLite, Qdrant, checkpointer, configuration, NVIDIA preflight) ·
`GET /api/system/config` (non-secret model/retrieval settings) · `POST /api/system/nvidia-check` (live check).
