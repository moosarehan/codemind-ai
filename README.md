# CodeMind AI

**Self-reflective RAG codebase intelligence assistant.** Import a repository (ZIP or GitHub), let CodeMind index its
code, docs, configuration, tests, Git history and issues, then ask questions and get answers that are **retrieved
only when needed, graded for relevance, checked claim-by-claim against evidence, rated for usefulness**, and returned
with clickable citations pinned to the indexed snapshot (file + line range, PDF page, commit, issue).

> CodeMind implements a **prompt-based, LangGraph workflow inspired by Self-RAG**
> ([Asai et al., 2023](https://arxiv.org/abs/2310.11511)). It does not train a model with reflection tokens; the
> RETRIEVE / ISREL / ISSUP / ISUSE reflections are structured LLM calls plus deterministic checks.

| Component | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic, SQLAlchemy 2 + Alembic, LangGraph 1.3 (+ `langgraph-checkpoint-sqlite`) |
| LLM + dense embeddings | NVIDIA hosted API (`https://integrate.api.nvidia.com/v1`) only - no fallback provider |
| Sparse retrieval | FastEmbed `Qdrant/bm25` (local CPU, lexical only) |
| Vector / hybrid search | Qdrant 1.20 native binary: named dense + sparse vectors, RRF fusion |
| App database | SQLite `data/codemind.db` (WAL, foreign keys, busy timeout) |
| Conversation memory | SQLite `data/checkpoints.db` via `AsyncSqliteSaver` |
| Parsing | Tree-sitter (tree-sitter-language-pack), Python `ast`, Docling (PDF/DOCX), markdown-it-py, safe YAML/TOML/JSON/XML |
| Jobs | SQLite-backed durable queue + separate worker process (leases, retries, cancellation) |
| Frontend | Next.js 16 (App Router) + secure Backend-for-Frontend, React 19, TypeScript (strict), Tailwind CSS 4, Radix, Motion, Three.js / React Three Fiber, React Flow, Monaco (self-hosted), TanStack Query, Zustand, RHF + Zod, Recharts. See `frontend/README.md` |

## Models (verified 2026-12-14)

The prompt specified `nvidia/nemotron-3-super-120b-a12b` and `nvidia/llama-nemotron-embed-1b-v2`. Both now return
**HTTP 410 "end of life"** on the hosted API (`/v1/models` no longer lists them). CodeMind therefore defaults to
their direct NVIDIA successors, verified with live requests:

| Purpose | Model | Verified behaviour |
|---|---|---|
| Text generation + all reflection stages | `nvidia/nemotron-3.5-super-vl-120b-a12b` | `/chat/completions`, `response_format: json_schema` accepted, `chat_template_kwargs.enable_thinking=false` supported; `reasoning_content` is ignored and never shown |
| Dense embeddings | `nvidia/nemotron-3.5-embed-1b` | `/embeddings`, `input_type` `query`/`passage`, 2048-d by default (`dimensions` supported), batches of 64 with ordered indices |

Both are configurable independently (`LLM_MODEL`, `DENSE_EMBEDDING_MODEL`); changing the embedding model creates a
new Qdrant collection and requires re-indexing.

## Quick start (Windows, no Docker)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1      # venv, npm, Qdrant binary, .env, migrations, demo data
notepad .env                                                     # set NVIDIA_API_KEY
powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1  # Qdrant, API, worker, frontend
```

Open **http://localhost:5173**, register, then import `data\demo\taskvault.zip` (the demo repository with Git
history) from **Import repository**. Details: [docs/INSTALL_WINDOWS.md](docs/INSTALL_WINDOWS.md) ·
feature walkthrough: [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) · problems: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Repository layout

```
backend/app/      api/ core/ database/ ingestion/ loaders/ chunking/ embeddings/ vectorstore/ retrieval/
                  intelligence/ self_rag/ (state, schemas, graph, routing, prompts/, nodes/) memory/ integrations/
                  workers/ evaluation/
backend/tests/    pytest suites (unit, integration, security, live)
backend/migrations/  Alembic (SQLite batch mode)
frontend/src/     app/(public|auth|workspace) components/{ui,layout,three,branding} features/ lib/{api,streaming,security} proxy.ts
datasets/         demo_repository/ (Dataset B source), evaluation/benchmark.jsonl (Dataset C)
scripts/          setup/start PowerShell scripts, build_demo_repo.py, build_benchmark.py, e2e_api.py, run_evaluation.py
docs/             ARCHITECTURE, API, INSTALL_WINDOWS, TROUBLESHOOTING, DEMO_GUIDE, EVALUATION
```

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) - processes, stores, indexing pipeline, retrieval, the 17-node graph, security
- [docs/API.md](docs/API.md) - REST + SSE endpoints (OpenAPI at `http://127.0.0.1:8000/docs`)
- [docs/EVALUATION.md](docs/EVALUATION.md) - datasets, baselines, metrics, measured results
- [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) - what is done, what was verified, known limitations

## Tests

```powershell
powershell -File scripts\run-tests.ps1          # backend (no NVIDIA calls) + frontend
powershell -File scripts\run-tests.ps1 -Live    # also the live NVIDIA integration tests
backend\.venv\Scripts\python.exe scripts\e2e_api.py   # full end-to-end against the running services
```

## Security notes

Private repository content is only sent to NVIDIA after explicit per-repository consent, with best-effort secret
redaction (line numbers preserved). Repository text is always treated as untrusted data in prompts. Secret scanning
is pattern-based and cannot catch every secret. Never commit `.env`.
