# CodeMind AI - Architecture

CodeMind AI is a prompt-based, LangGraph implementation **inspired by** Self-RAG
([Asai et al., *Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection*](https://arxiv.org/abs/2310.11511)).
It does **not** train a model with reflection tokens: the four reflection decisions (RETRIEVE, ISREL, ISSUP, ISUSE)
are separate, versioned, structured-output prompts to an NVIDIA-hosted LLM, combined with deterministic checks.

## Processes (native Windows, no containers)

```
+-------------+   HTTP/SSE   +-------------------+   SQL (WAL)   +---------------------+
|  React SPA  | -----------> |  FastAPI (uvicorn) | <-----------> | data/codemind.db    |  app data, chunks, symbols,
| Vite :5173  |              |  :8000             |               | (SQLite, Alembic)   |  edges, git, jobs, reports
+-------------+              |  LangGraph Self-RAG| <-----------> | data/checkpoints.db |  LangGraph AsyncSqliteSaver
                             +---------+---------+               +---------------------+
                                       |  REST                          ^  claims jobs (lease)
                                       v                                |
                             +-------------------+   upsert/query  +----+----------------+
                             | Qdrant :6333      | <-------------- | Indexing worker      |  python -m app.workers.sqlite_job_worker
                             | dense + BM25, RRF |                 | (separate process)   |  -> Docling child process for PDF/DOCX
                             +-------------------+                 +---------+------------+
                                                                             |  HTTPS (chat + embeddings)
                                                                             v
                                                          https://integrate.api.nvidia.com/v1
```

| Store | Contents |
|---|---|
| `data/codemind.db` | users, sessions, workspaces/memberships, repositories, snapshots, file manifest, documents, canonical chunks, symbols, dependency edges, commits/file changes, issues/PRs, conversations, messages, citations, indexing jobs/events, retrieval logs, reflection reports, evaluation runs/results, embedding cache, audit log |
| `data/checkpoints.db` | LangGraph checkpoints per `thread_id` (conversation memory) |
| Qdrant `codemind_chunks_<fingerprint>` | one point per chunk: named vectors `dense` (NVIDIA, cosine) and `sparse` (BM25, IDF modifier) + provenance payload |
| `data/repositories/<repo_id>/` | `source/` working tree, `blobs/` content-addressed file copies (serve any preserved snapshot), `incoming/` staged uploads |

## Ingestion and indexing

1. **Import**: ZIP upload (validated, ZIP-Slip/symlink/bomb-safe, nested root detection, uploaded `.git` neutralised)
   or GitHub clone (https + host allow-list, hardened git: hooks disabled, no submodules, no external diff/textconv,
   credentials only via `GIT_CONFIG_*` env). Explicit consent for sending content to NVIDIA is required.
2. **RepositoryScanner** (`ingestion/scanner.py`): `.gitignore`-aware, excludes dependency/build/cache dirs,
   binaries, media, minified/generated files, lockfiles (optional), credentials; classifies into
   SOURCE_CODE / DOCUMENTATION / CONFIGURATION / TEST / DATABASE_SCHEMA / MIGRATION / API_SPECIFICATION.
3. **Loaders** (`loaders/`): SourceCode (Tree-sitter + Python `ast`), Markdown, PDF + DOCX (Docling, in an isolated
   child process with timeout and content-hash cache), Configuration (safe parsers), GitHistory, Issues (GitHub API,
   local export `.codemind/issues.json`), Jira (optional). All content passes the line-preserving secret redactor.
4. **Chunking** (`chunking/`): A) AST chunks per function/class/method/component/type/import group/module code;
   B) large classes -> verbatim class header parent + method children; C) oversized functions split at statement
   boundaries with shared parent symbol and ordered segments; D) heading-aware Markdown / Docling HybridChunker;
   E) JSON/YAML/TOML/SQL/Dockerfile/OpenAPI sections with key paths; F) commit + per-file diff/hunk chunks;
   G) line-aware fallback marked `fallback_parsed`. Context headers (file, symbol, signature, parent, imports) are
   used only for embeddings; citations always use the verbatim text and original line numbers.
5. **Code intelligence** (`intelligence/`): symbols + raw references per file; resolution into IMPORTS, CALLS,
   INHERITS, DEFINES, REFERENCES, TESTS, USES_MODEL, EXPOSES_ROUTE edges with RESOLVED/POSSIBLE/UNRESOLVED status
   and confidence; recursive-CTE traversals for callers, callees, impact and related tests.
6. **Embeddings + Qdrant**: NVIDIA `/embeddings` with `input_type=passage` (queries use `query`), dimension
   discovered by preflight, every response validated, SQLite embedding cache; FastEmbed `Qdrant/bm25` sparse vectors
   with identifier-aware normalisation; deterministic point ids.
7. **Staged publication**: snapshot rows are written as PENDING/INDEXING; after Qdrant upserts the SQLite chunk count
   must equal the Qdrant point count for the snapshot; only then does one short transaction mark it READY and switch
   the repository's active snapshot. Failures/cancellations clean both stores. **Incremental refresh** reuses
   unchanged files' chunks, analyses and cached embeddings, reparses changed ones, rebuilds the dependency graph,
   loads only new commits, and keeps old snapshots for pinned conversations (retention: 3).

The worker claims jobs with one atomic `UPDATE ... WHERE id = (SELECT ...) RETURNING`, holds a lease renewed by a
heartbeat thread, re-queues transient failures with backoff, honours cancellation between stages, and expired
leases are reclaimed (verified live: a killed worker's job was resumed as attempt 2 and published).

## Retrieval

`retrieval/hybrid.py`: query embedding (NVIDIA) + BM25 query vector; `query_points` with two `Prefetch` legs
(dense, sparse; ~30 each) that **both** carry the mandatory workspace/repository/snapshot (+source type) filter, fused
with `FusionQuery(RRF)`; candidates are re-validated against the authorised scope in SQLite; containment de-dup;
optional deterministic identifier reranker; top-k (default 10). RRF scores are rank scores, not probabilities.
Specialised read-only tools: exact symbol lookup, bounded file range reads, dependency analysis, commit/diff search,
latest commits, issue/PR search, parent and neighbour expansion.

## Self-RAG LangGraph workflow

State: `self_rag/state.py` (`TypedDict`; `messages` uses `add_messages`; every other field is reset per question).

| # | Node | Purpose |
|---|---|---|
| 1 | `validate_input` | authz (membership, thread ownership), consent, snapshot READY + same embedding config, question length |
| 2 | `contextualize_question` | follow-up -> standalone question (recent turns + running summary) |
| 3 | `retrieval_decision` | **RETRIEVE**: NO_RETRIEVAL / RETRIEVE_CODE / ... / MULTI_SOURCE_RETRIEVAL; deterministic safeguard forces retrieval for repository phrasing, known symbols/paths or low confidence |
| 4 | `direct_generation` (+`direct_regeneration`) | general answer, no repository claims, citations stripped |
| - | `scope_and_usefulness_check` | ISUSE + scope; may switch to retrieval |
| 5 | `retrieval_planner` | LLM plan + deterministic augmentation (validated symbols, mentioned files, git/issue/dependency needs, follow-up symbols) |
| 6-7 | `retrieval_execution` | concurrent hybrid search + specialised tools (only those planned) |
| 8 | `evidence_merger` | dedupe, provenance, `E#` ids, per-file limits, parent expansion, injection flagging |
| 9 | `relevance_grader` | **ISREL** in batches of 8 (RELEVANT / PARTIALLY_RELEVANT / IRRELEVANT) |
| 10 | `evidence_sufficiency` | LLM judgement + deterministic source-coverage and snapshot-consistency checks |
| 11 | `query_rewriter` | new queries from missing-evidence feedback (retrieval counter +1) |
| 12 | `generation` | evidence-grounded answer citing `[E#]` |
| 13 | `grounding_grader` | **ISSUP**: deterministic citation validation (ids, boundaries, unknown paths) + claim extraction + claim verification |
| 14 | `regenerate` | revision from ISSUP/ISUSE feedback (generation counter +1) |
| 15 | `usefulness_grader` | **ISUSE** 1-5, threshold 4 |
| 16 | `finalize` | `[E#]` -> `[n]` with full provenance, limitations, AI message appended |
| 17 | `insufficient_evidence` | explicit "no evidence" statement or partial answer restricted to verified evidence |

Termination: every conditional edge checks its counter (`MAX_RETRIEVAL_RETRIES`, `MAX_GENERATION_RETRIES`), a
wall-clock deadline (`MAX_EXECUTION_SECONDS`) and LangGraph's `recursion_limit` (`MAX_GRAPH_STEPS`). Unit tests drive
worst-case loops to prove termination. Streaming sends node status events; the answer is sent only after finalisation.

## Security model

Opaque bearer sessions (SHA-256 stored, revocable), Argon2id passwords, 404-on-unauthorised for workspaces,
repositories, threads, jobs and files, path traversal and symlink refusal on file reads, safe Markdown (no raw HTML),
CSP, CORS allow-list, rate limits (API, login, register, chat), encrypted integration tokens (Fernet from
`APP_SECRET_KEY`), credential-free audit log, secret redaction before embedding/LLM calls, untrusted-evidence policy in
every prompt with delimiter neutralisation, consent gate, SSRF-safe git URLs, never executing repository code.
Secret scanning is pattern-based and cannot detect every secret.
