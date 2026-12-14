# Demonstration guide

Prerequisites: services running (`scripts\start-all.ps1`), `NVIDIA_API_KEY` set, demo built
(`scripts\build_demo_repo.py` -> `data\demo\taskvault.zip`, 18 commits, includes `.git`).

## 1. Account, workspace, import

1. Open http://localhost:5173 -> **Register** (display name, email, password >= 10 chars with letters and digits).
   A personal workspace is created; more can be created via `POST /api/workspaces`.
2. **Import repository** -> *ZIP upload* -> drop `data\demo\taskvault.zip`, tick the NVIDIA processing consent,
   **Import and index**. Progress streams live (SSE): preparing -> scanning -> parsing (Docling converts the PDF/DOCX
   in a child process) -> git_history -> dependencies -> chunks -> embedding -> verifying -> published.
   *Public GitHub*: paste e.g. `https://github.com/encode/httpx`, **Load branches**, pick a branch, import
   (issues/PRs are pulled through the GitHub API, rate-limited without a token). *Private GitHub*: save a
   fine-grained read-only token (Contents, Issues, Pull requests, Metadata) or use OAuth if configured, then select it.
3. **Dashboard** shows branch, latest indexed commit, files/chunks/symbols/commits, status, recent conversations;
   **Refresh** re-indexes (Git: fetch latest; ZIP: upload a new archive on the refresh endpoint) incrementally;
   **Delete** removes rows, vectors, checkpoints and stored files.

## 2. Repository explorer

**Explorer**: VS Code-style tree with file filter and symbol search; Monaco read-only viewer with line numbers and
highlighted ranges (`?path=...&start=..&end=..&snapshot=..`); side panel with category, parse status, redaction
count, symbols, imports, related tests (from the dependency graph) and commits touching the file.

## 3. Chat with Self-RAG (the eight required scenarios)

Open **AI chat** -> **New chat**. During each run the workflow streams node-by-node status; the answer appears only
after verification. Every answer has a **Reflection report** link.

| # | Ask | What to observe |
|---|---|---|
| 1 | *What is dependency injection?* | Route `retrieval_decision -> direct_generation -> scope_and_usefulness_check -> finalize`; report shows **Qdrant calls 0**, no citations |
| 2 | *Where is authentication implemented in this repository?* | Hybrid retrieval, ISREL grades, ISSUP claims, ISUSE score; citations open `backend/app/...` files at exact lines |
| 3 | *Why was the token validation function changed?* | Git commit "Fix: reject expired access tokens in validate_token (fixes #3)", its diff, issue #3 and PR #7; the answer attributes intent to the commit/issue text and labels inferences |
| 4 | *What modules would be affected if I changed the login function?* | Dependency evidence from SQLite edges: confirmed (RESOLVED) vs potential (POSSIBLE) dependents, `POST /api/auth/login`, related tests |
| 5 | Self-correction: *How are uploaded files protected from path traversal?* (wording avoids identifiers) | Watch for `evidence_sufficiency` PARTIAL -> `query_rewriter` -> second retrieval; retries never exceed `MAX_RETRIEVAL_RETRIES` (deterministic proof: `backend/tests/test_graph.py::test_irrelevant_evidence_triggers_query_rewrite_then_succeeds`) |
| 6 | Hallucination prevention | ISSUP flags unsupported claims -> `regenerate` (visible in route/claims table). Deterministic proof: `test_graph.py::test_unsupported_claim_regenerated` (an injected "rotates keys hourly" claim is removed) |
| 7 | *How does the Google OAuth login flow work in this repository?* | `insufficient_evidence` or an answer that states no OAuth implementation exists - no invented code |
| 8 | Multi-turn: *Explain the authentication module.* -> *Which tests cover it?* -> *What happens if I remove token expiration?* | Follow-ups are rewritten to standalone questions (shown in the report); tests from `test_security.py` / `test_auth_api.py`; the third answer ties to issue #3 and `test_expired_token_is_rejected` |

Also try the intentional discrepancies: *Does the documentation match the implementation for password hashing?*
(docs: bcrypt; code: PBKDF2) and *Does the documented token lifetime match the code?* (60 vs 30 minutes).

Other chat features: conversation list with rename/delete, **Snapshot** selector (switching pins the thread to
another snapshot and inserts a visible transition message), **Stop** (aborts; nothing unverified is shown),
**Retry**, suggested questions, copy buttons on code blocks, citations that open the explorer at the cited lines
(GitHub repositories also link to `github.com/.../blob/<indexed-sha>/path#Lx-Ly`).

Resume: restart the API (`Ctrl+C`, `scripts\start-api.ps1`) and reopen the conversation - history and graph state
come from `data\codemind.db` and `data\checkpoints.db`.

## 4. Reflection dashboard

Shows: retrieval required, decision + confidence + reason, safeguard overrides, query count, Qdrant calls,
retrieved/relevant/rejected counts, sufficiency, ISSUP label + deterministic citation check, ISUSE score + feedback,
retrieval/generation retries, LLM calls, tokens, latency, model, per-node usage; a React Flow rendering of the real
LangGraph with the executed route highlighted; per-node decision summaries; ISREL table; claim verdicts.
No chain-of-thought is requested or displayed.

## 5. Dependency visualization

**Dependencies**: module import overview, or search a symbol (e.g. `login_user`) to see its neighbourhood (blue =
RESOLVED, dashed amber = POSSIBLE), callers, callees, related tests, and impact (confirmed vs potential, exposed
routes). Click nodes to navigate.

## 6. Git history explorer

**Git history**: commit timeline, message, parents, modified files with coloured diffs, related issues/PRs, and
**Ask about this commit** (prefills a chat question). *Issues & PRs* tab lists imported issues and pull requests.

## 7. Scripts

- `scripts\e2e_api.py` - automated version of steps 1-3 plus refresh/incremental checks (writes `data\e2e\*.json`).
- `scripts\run_evaluation.py` - baselines vs Self-RAG on Dataset C (see [EVALUATION.md](EVALUATION.md)).
