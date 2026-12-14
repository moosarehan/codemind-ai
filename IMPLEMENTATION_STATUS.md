# Implementation status

Last updated: 2026-12-14. Environment: Windows 10 19045, Python 3.12.10, Node 24.16, Git 2.53, Qdrant 1.20.3
(native binary), 8 GB RAM, project on an HDD with Windows Defender real-time scanning.

Legend: **Done + verified** = implemented and exercised by an automated test or a live run recorded here.
**Done, not live-verified** = implemented, unit-tested where possible, but not exercised against the real external
service in this environment.

## External verification and deviations

| Item | Finding |
|---|---|
| `nvidia/nemotron-3-super-120b-a12b` | **HTTP 410 end of life** (live request, 2026-12-14). Replaced by `nvidia/nemotron-3.5-super-vl-120b-a12b` (verified: chat, `json_schema` response format, `enable_thinking` toggle, separate `reasoning_content` field which is discarded). |
| `nvidia/llama-nemotron-embed-1b-v2` | **HTTP 410 end of life**. Replaced by `nvidia/nemotron-3.5-embed-1b` (verified: `input_type` query/passage, 2048-d default, `dimensions` param, `truncate=NONE`, batch 64 ordered). |
| Qdrant on Windows | Official `qdrant-x86_64-pc-windows-msvc.zip` v1.20.3 works natively (no WSL/Docker needed). |
| Docling | 2.158 works on CPU; heavy on 8 GB RAM / HDD (two small documents took ~14 min under memory contention). Now runs in an isolated child process with timeout + content-hash cache. |
| Dependency conflict | Docling pulled `huggingface-hub` 2.x (FastEmbed requires < 2.0). Resolved with `transformers 4.57.6` + `huggingface-hub 0.36.2`; `pip check` clean. |

## Phase status

| Phase | Status | Evidence |
|---|---|---|
| 1 Foundation (config, SQLite + Alembic, checkpointer, Qdrant, worker, health/ready, NVIDIA preflight) | Done + verified | `/ready` all green incl. live NVIDIA preflight; migrations `0001_initial`, `0002_fk_indexes`; FK/WAL/busy-timeout checked |
| 2 Ingestion (ZIP, public Git, scanner/classifier, safe storage, jobs, SSE progress) | Done + verified | `test_ingestion.py`, `test_api_security.py`, E2E upload + SSE; public GitHub clone path covered by `ls-remote`/URL tests (full clone of a public repo: see "not live-verified") |
| 3 Loaders + chunking (Tree-sitter/ast, Markdown, Docling PDF/DOCX, config, Git, fallback) | Done + verified | `test_chunking.py`; demo index: 41 files, 30 AST_OK, 2 DOCLING, 0 failures |
| 4 Retrieval (NVIDIA dense, BM25 sparse, Qdrant hybrid RRF, filters, symbol search) | Done + verified | `test_qdrant_integration.py` (isolation), smoke runs (hybrid/dense/sparse), wrong-snapshot scope returns 0 |
| 5 Code intelligence (symbols, edges, callers/callees, tests, impact, Git retrieval) | Done + verified | `test_intelligence.py`; E2E dependency + commit checks |
| 6 Self-RAG backend (17 nodes, routing, bounded retries) | Done + verified | `test_graph.py` (9 deterministic scenarios), `test_routing_evidence.py` (termination proofs), live E2E routes |
| 7 Memory + conversations (checkpointer, threads, resume, summarization, snapshot pinning) | Done + verified | E2E resume/pinning checks; `test_graph.py::test_state_resets_per_turn_and_messages_persist` |
| 8 Frontend | **Rebuilt in Next.js** (2026-12-14): all pages, 3D Neural Core, secure BFF | tsc 0, ESLint 0, build OK, Vitest 27/27, Playwright 17/17 + populated-page check. Details: `frontend/IMPLEMENTATION_STATUS.md` |
| 9 Integrations (private GitHub, issues/PRs, Jira, incremental indexing, configurable models) | Partly live-verified | incremental refresh verified live (E2E); local issue export verified; GitHub/Jira API clients implemented, not live-verified (no credentials) |
| 10 Evaluation + verification | Benchmark (150 q) built; evaluation run on a 32-question stratified held-out subset x 3 modes. **Not run:** the full 100-question held-out set and the two ablation modes (implemented; commands in docs/EVALUATION.md) | `data/evaluation/runs/heldout-stratified-32/` |

## Acceptance criteria

| # | Criterion | Status |
|---|---|---|
| 1 | Upload/import repository | Verified (ZIP live; GitHub clone code path implemented, URL/branch validation tested) |
| 2 | Loads and parses supported files | Verified |
| 3 | Code chunks keep syntax + original lines | Verified (`test_chunking.py` asserts chunk text == original line range) |
| 4 | Code + docs indexed in Qdrant | Verified (SQLite count == Qdrant count before publish) |
| 5 | Dense + BM25 with rank fusion | Verified |
| 6 | General questions bypass retrieval | Verified live (0 Qdrant queries) |
| 7 | Repository questions retrieve evidence | Verified live |
| 8 | Evidence graded for relevance | Verified (ISREL per item, rejected documents tracked) |
| 9 | Unsupported claims detected/handled | Verified (deterministic test + live regenerations observed) |
| 10 | Insufficient retrieval triggers query rewriting | Verified (test + live routes with `query_rewriter`) |
| 11 | Insufficient answers trigger regeneration | Verified |
| 12 | Every retry loop terminates | Verified (counter + deadline + recursion limit; worst-case loop tests) |
| 13 | Citations resolve to actual evidence | Verified (E2E resolves cited files/lines through the API) |
| 14 | Resume after restart | Verified (API restarted between runs; conversations and checkpoints persisted in SQLite) |
| 15 | Git history questions use actual history | Verified live |
| 16 | Dependency analysis from structured relationships | Verified |
| 17 | Private repositories isolated between users | Verified (`test_api_security.py` isolation tests) |
| 18 | Malicious repository content cannot override instructions | Mitigated + tested: untrusted-evidence policy, delimiter neutralisation, injection flagging, adversarial benchmark question; LLM behaviour cannot be *guaranteed* |
| 19 | Incremental indexing | Verified live (E2E refresh: unchanged files reused, 1 modified + 1 added) |
| 20 | Reproducible baselines | Implemented (`scripts/run_evaluation.py`, pinned benchmark commit) |
| 21 | Tests report actual outcomes | See "Test results" |
| 22 | Unsupported features documented | See "Limitations" |
| 23 | SQLite for app data / git / deps / conversation metadata; SQLite checkpointer | Verified |
| 24 | Qdrant stores NVIDIA dense + local BM25 with hybrid RRF | Verified |
| 25 | All generation/embeddings via NVIDIA, no silent fallback | Verified (single provider; 404/410 raise `ProviderModelUnavailable`) |
| 26 | Jobs survive worker restart; incomplete snapshots never published | Verified live (killed worker; job reclaimed as attempt 2 and published) + `test_worker.py` |

## Test results (actual, 2026-12-14)

| Suite | Result |
|---|---|
| Backend, all non-live tests (`pytest -m "not live"`, 131 collected) | **127 passed, 1 skipped**, 1 failed + 1 error in the full run: both were Qdrant `ReadTimeout`s (fixed 60 s client timeout) while the benchmark evaluation was loading the same HDD. After making the timeout configurable (`QDRANT_TIMEOUT_SECONDS`, default 180) the Qdrant + persistence suites were re-run: **6/6 passed**. |
| Skipped test | `test_scanner_skips_symlinks` - Windows needs Developer Mode to create symlinks; symlink rejection is covered by the ZIP tests |
| Live NVIDIA tests (`pytest -m live`) | **2/2 passed** (structured chat output; query/passage embeddings, dimension check, semantic ranking) |
| Frontend type-check (`tsc`) | clean |
| Frontend unit tests (vitest) | (Vite frontend, superseded) **7/7 passed** (XSS-safe Markdown, `javascript:` link stripping, citation linking, citation targets). Uses the `vmThreads` pool: Vitest's fixed 60 s worker start-up timeout was exceeded with the default pools on this machine |
| Frontend production build | OK (strict CSP meta injected only into the build) |
| Demo repository's own tests | 22/22 passed |
| End-to-end against live services (`scripts/e2e_api.py`) | **31/31 checks passed** (transcript `data/e2e/e2e_1797207315.json`) |
| Browser walkthrough (built-in browser) | login, dashboard, chat (resumed thread, citations, reflection badges), citation -> explorer at highlighted lines of the pinned snapshot, reflection dashboard with React Flow route, dependency graph, Git history with diff. Found and fixed: a `useEffect` returning a Promise (blank chat page), CSP blocking the dev-server preamble, explorer header overflow. |
| Benchmark evaluation | `heldout-stratified-32`: 32 questions x 3 modes, 0 errors (results in docs/EVALUATION.md) |

## Round 3 (2026-12-14): streaming, latency, public GitHub, Lighthouse

Details in `docs/PERFORMANCE.md`. Answer latency on the same 32 questions: mean 84.3 → 55.5 s, median 60.7 → 29.6 s,
P95 226 → 125 s, judged correctness 0.942 → 0.940. Live draft-token streaming from NVIDIA. Warm ingestion 33 → 16–19 s.
Public GitHub import (httpx) verified end to end through the UI. Two ingestion bugs fixed: a content-screening
refusal no longer fails a whole import, and GitHub rate limits no longer drop all issues. Lighthouse: desktop 88–100,
mobile 77–89, accessibility 100. Backend: graph, provider, routing and GitHub tests pass (45 + 3 new).

## Limitations (honest list)

- Prompt-based Self-RAG-inspired workflow, not a trained reflection-token model; reflection scores are LLM judgements,
  not calibrated probabilities. ISUSE/judge scores are not measured accuracy.
- Live Self-RAG answers take ~15-110 s and 3-20 LLM calls on the hosted endpoint (measured); the reflection loop
  trades latency/tokens for grounding.
- Dependency analysis: full for Python (ast) and JS/TS (tree-sitter); other languages get symbols + DEFINES only.
  Dynamic dispatch, reflection, monkey patching, DI containers and string-built calls are not resolved; heuristic
  name matches are labelled POSSIBLE.
- GitHub OAuth, private GitHub clones, GitHub issues/PR import and Jira were not exercised against the real services
  (no credentials provided). Public GitHub cloning requires network access to github.com and was not run end-to-end
  in this session to save time; URL validation and `ls-remote`-based branch listing are implemented.
- Shallow clones (`MAX_GIT_COMMITS`, default 300) limit history; the snapshot records `history_truncated` and the
  answer reports it.
- Secret detection is regex-based and cannot find every secret; redaction preserves line numbers.
- Docling (CPU torch) is slow on low-memory machines; conversion is isolated with a timeout and cached.
- Rate limiting and OAuth state are in-process (single API process). Revoked integration tokens are not auto-rotated.
- Frontend limitations (Next.js rebuild): see `frontend/IMPLEMENTATION_STATUS.md`.
