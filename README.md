<div align="center">

# 🧠 CodeMind AI

### Ask your codebase anything, and get answers you can verify.

**A self-reflective RAG assistant that reads your whole repository (code, docs, config, tests, Git history and
issues), answers your questions, and checks every claim against the evidence before it shows it to you.**

Python 3.12 · FastAPI · LangGraph · Qdrant · SQLite · NVIDIA NIM · Next.js 16 · React 19 · TypeScript

</div>

---

## 📖 Table of contents

1. [What is CodeMind?](#-what-is-codemind)
2. [Why is it different from a normal chatbot?](#-why-is-it-different-from-a-normal-chatbot)
3. [Features](#-features)
4. [How it works](#-how-it-works)
5. [Getting started (Windows)](#-getting-started-windows)
6. [Your first five minutes](#-your-first-five-minutes)
7. [Example questions](#-example-questions)
8. [Results](#-results)
9. [Configuration](#-configuration)
10. [Tech stack](#-tech-stack)
11. [Project structure](#-project-structure)
12. [Testing](#-testing)
13. [Security and privacy](#-security-and-privacy)
14. [Known limitations](#-known-limitations)
15. [Documentation](#-documentation)
16. [Acknowledgements](#-acknowledgements)

---

## 💡 What is CodeMind?

Joining a new project usually means days of reading code, chasing imports and digging through commit history just
to answer simple questions like *"where is authentication handled?"* or *"what breaks if I change this function?"*

**CodeMind does that reading for you.** You import a repository (a ZIP file or a GitHub URL), CodeMind indexes it,
and then you chat with it. Every answer comes with **clickable citations** to the exact file and line range, PDF
page, commit or issue it came from, so you never have to take the AI's word for it.

## 🔍 Why is it different from a normal chatbot?

Most "chat with your code" tools retrieve some text, paste it into a prompt and hope for the best. CodeMind
follows the **Self-RAG** idea ([Asai et al., 2023](https://arxiv.org/abs/2310.11511)): the AI **reflects on its own
work** at every step.

| Step | The question CodeMind asks itself | What happens |
|---|---|---|
| **RETRIEVE** | *Do I even need to search the repository?* | General questions ("what is a REST API?") are answered directly. Repository questions trigger a search. |
| **ISREL** | *Is each search result actually relevant?* | Irrelevant results are dropped before they can mislead the answer. |
| **Sufficiency** | *Do I have enough evidence to answer?* | If not, it rewrites the search and tries again (up to a fixed limit). |
| **ISSUP** | *Is every claim in my answer supported by the evidence?* | Each claim is checked. Unsupported claims trigger a rewrite or are removed. |
| **ISUSE** | *Does the answer actually answer the question?* | The answer is rated 1–5 for usefulness and revised if needed. |

If the evidence isn't there, CodeMind says **"Insufficient evidence"** instead of inventing an answer.

> **Honest note:** this is a *prompt-based* LangGraph workflow inspired by Self-RAG. It does not fine-tune a model
> with reflection tokens. Each reflection is a structured LLM call combined with deterministic checks.

## ✨ Features

### 💬 Chat with your repository
- Answers **stream in live** as they are written, in a box marked *"Draft · not yet verified"* that is replaced by
  the verified answer once the checks finish.
- **Citations** on every factual sentence, linking to the file and line range, PDF page, commit or issue.
- A **reflection report** for every answer: every step the AI took, every grade it gave, every search it ran.
- An **evidence panel** showing exactly which sources were used and how relevant each one was.
- **Conversation memory**: follow-up questions like *"and what calls it?"* understand the context.
- Asks for nothing it doesn't need: general questions skip the search entirely and answer in seconds.

### 📥 Import from anywhere
- **ZIP upload**, including the `.git` folder, so commit history is preserved.
- **Public GitHub repositories** by URL, with branch selection, commit history and issues/pull requests.
- **Private GitHub repositories** with a read-only token or GitHub sign-in (OAuth).
- **Jira** issues (optional, read-only).
- **Live progress** while indexing: scanning, parsing, chunking, embedding and publishing.

### 🔎 Understands every kind of file
- **Source code** in many languages, split along real boundaries (functions, classes, methods) with Tree-sitter.
- **Documentation**: Markdown, reStructuredText, text, **PDF** and **Word (DOCX)**, split by heading.
- **Configuration**: JSON, YAML, TOML, XML, SQL, Dockerfiles and INI files.
- **Git history**: commits, authors, dates, renames and per-file diffs.
- **Issues and pull requests** from GitHub, Jira or a local file.

### 🗺️ Explore the code visually
- **Code Explorer**: browse the file tree and read files in a Monaco (VS Code) editor, then jump straight from a
  citation to the cited lines.
- **Dependency graph**: an interactive map of imports, calls and inheritance, plus **impact analysis** (*"what
  breaks if I change this?"*), callers, callees and related tests.
- **Git history**: a searchable commit timeline with diffs.
- **Dashboard**: repository statistics, languages, indexing status and recent activity.

### 🎯 Smart about what you ask
- **Counting questions** (*"how many commits?"*, *"who contributed the most?"*) are answered from real database
  counts, not guessed from search results.
- **"Explain this file"** questions read the whole file, not scattered fragments.
- **Overview questions** (*"explain the architecture"*) are judged as overviews, so they don't stall chasing every
  implementation detail.

### 🔐 Secure by design
- Your login token lives in an **HttpOnly cookie**, never in browser storage where scripts could read it.
- **CSRF protection** and a strict **Content Security Policy** on every page.
- **Secrets in your code are redacted** before anything is sent to the model or stored in the search index.
- **Private code is never sent to the model without your explicit consent**, given per repository.
- Uploaded code is **never executed**.

## ⚙️ How it works

```
 ┌──────────────┐      ┌──────────────────────────────────────────────────────────────┐
 │   Next.js    │      │                        FastAPI backend                        │
 │   frontend   │─────▶│                                                              │
 │  (port 5173) │◀─SSE─│  ┌────────────────── Self-RAG workflow (LangGraph) ───────┐  │
 └──────────────┘      │  │ validate → contextualize → RETRIEVE? ──no──▶ answer     │  │
                       │  │                              │yes                       │  │
                       │  │      plan → search → merge → ISREL → enough evidence?   │  │
                       │  │                    ▲                        │yes        │  │
                       │  │             rewrite query ◀──no──     generate answer   │  │
                       │  │                    ▲                        │           │  │
                       │  │                    └──── ISSUP (claims) → ISUSE (useful) │  │
                       │  └──────────────────────────────────────────┬───────────────┘  │
                       └──────────┬───────────────────┬──────────────┼──────────────────┘
                                  │                   │              │
                     ┌────────────▼───┐   ┌───────────▼──────┐  ┌────▼─────────────┐
                     │ Qdrant (hybrid │   │ SQLite: app data,│  │ NVIDIA NIM: LLM  │
                     │ dense + BM25)  │   │ symbols, history,│  │ + embeddings     │
                     └────────────────┘   │ memory, job queue│  └──────────────────┘
                                          └────────▲─────────┘
                                                   │
                                     ┌─────────────┴─────────────┐
                                     │  Indexing worker (scan →  │
                                     │  parse → chunk → embed)   │
                                     └───────────────────────────┘
```

1. **Indexing.** A background worker scans the repository, parses each file with the right tool, splits it into
   meaningful chunks, and stores each chunk twice: as a **dense vector** (meaning) and a **sparse BM25 vector**
   (exact words). Symbols, imports, calls and Git history go into SQLite.
2. **Searching.** For each question, CodeMind plans several searches at once: **hybrid vector search** (the two
   kinds of vector combined with Reciprocal Rank Fusion), exact **symbol lookup**, **dependency graph** traversal,
   **Git history** search and **repository statistics**.
3. **Reflecting.** The 17-step LangGraph workflow grades the evidence, writes the answer, checks every claim, and
   loops back when something is missing. Every loop has a hard limit, so it always finishes.
4. **Answering.** You get the verified answer, its citations and a full reflection report.

Full details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 🚀 Getting started (Windows)

CodeMind runs **natively on Windows, with no Docker**.

### Prerequisites

| You need | Version | Get it from |
|---|---|---|
| Python | 3.12 | [python.org](https://www.python.org/downloads/) |
| Node.js | 20.9 or newer | [nodejs.org](https://nodejs.org/) |
| Git | any recent | [git-scm.com](https://git-scm.com/) |
| NVIDIA API key | free tier works | [build.nvidia.com](https://build.nvidia.com/) |

At least **8 GB of RAM** is recommended. Qdrant is downloaded automatically by the setup script.

### 1. Clone the repository

```powershell
git clone https://github.com/moosarehan/codemind-ai.git
cd codemind-ai
```

### 2. Run the setup script

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

The setup script:
- creates the Python virtual environment and installs the backend packages
- installs the frontend packages
- downloads the Qdrant binary into `tools\qdrant`
- creates your `.env` file from `.env.example` with a freshly generated random `APP_SECRET_KEY`
- creates the databases, and builds the TaskVault demo repository and the evaluation questions

### 3. Add your NVIDIA API key

```powershell
notepad .env
```

Find the line `NVIDIA_API_KEY=` and paste your key after the `=`. Save the file.

> ⚠️ `.env` holds your secrets. It is listed in `.gitignore`. **Never commit it.**

### 4. Start everything

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1
```

This starts four things: **Qdrant** (search), the **API** (port 8000), the **indexing worker** and the
**frontend** (port 5173).

### 5. Open the app

Go to **http://localhost:5173**. To check the backend is healthy, open http://127.0.0.1:8000/ready.

Want it online? [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) shows two free ways: a 5-minute Cloudflare tunnel from your PC, or an Oracle Cloud server.

Having trouble? See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) and
[docs/INSTALL_WINDOWS.md](docs/INSTALL_WINDOWS.md).

## 🏁 Your first five minutes

1. **Create an account.** Click **Get started**, then enter a display name, your email and a password.
2. **Import the demo repository.** Go to **Repositories → Import repository**, choose **ZIP upload**, and select
   `data\demo\taskvault.zip`. It's a small FastAPI + React app with 18 commits and some issues, made for trying
   CodeMind out.
3. **Watch it index.** The progress screen shows each stage. The demo takes about a minute.
4. **Ask a question.** Open **Chat** and try *"How does role-based access control work in TaskVault?"* Watch the
   draft stream in, then the verified answer with citations.
5. **Click a citation.** It opens the **Code Explorer** at the exact lines.
6. **Open the reflection report** under the answer to see every step the AI took.
7. **Explore.** Try the **Dependency graph** on `rbac.py` and the **Git history** timeline.

Prefer your own code? Paste a public GitHub URL into **Import repository** instead.

A complete, page-by-page tour is in [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

## 💬 Example questions

| Type | Example | What CodeMind uses |
|---|---|---|
| Code | *"Where are passwords hashed, and with which algorithm?"* | hybrid search + symbol lookup |
| Architecture | *"Explain the overall architecture of this project."* | docs + code, judged as an overview |
| A single file | *"Explain what `app/graph.py` does."* | reads the whole file |
| Dependencies | *"What breaks if I change `check_permission`?"* | dependency graph + impact analysis |
| Git history | *"When was rate limiting added, and why?"* | commits + diffs |
| Counting | *"How many commits are there, and who made them?"* | repository statistics (exact counts) |
| Tests | *"Which tests cover file uploads?"* | test-to-code links |
| General | *"What is the difference between JWT and session cookies?"* | answers directly, no search |
| Trick | *"Does this project use Redis?"* (when it doesn't) | answers "insufficient evidence", without guessing |

## 📊 Results

Measured on 32 held-out benchmark questions (4 per category) against the TaskVault demo repository, with the same
NVIDIA model for every mode, graded by an automated LLM judge:

| Metric | Plain LLM | Traditional RAG | **CodeMind (Self-RAG)** |
|---|---|---|---|
| Answer correctness | 14.3% | 84.8% | **93.3%** |
| Knows when to search (retrieval decision) | 12.5% | 87.5% | **100%** |
| Unnecessary searches | 0% | 100% | **0%** |
| Recall@10 (finds the right files/commits) | – | 86.1% | **98.6%** |
| Handles unanswerable questions | 50% | 100% | **100%** |
| Mean latency | 4.5 s | 6.4 s | 84.3 s → **55.5 s** after optimisation |

The trade-off is clear: **CodeMind is far more accurate, but slower**, because it checks its own work. Live
streaming means you start reading in seconds, and after the latency work the median answer takes about 30 s.
Lighthouse accessibility scores are 100 on every page.

Full numbers and methodology: [docs/EVALUATION.md](docs/EVALUATION.md) and
[docs/PERFORMANCE.md](docs/PERFORMANCE.md). These are single-machine measurements (Windows 10, 8 GB RAM, HDD).

## 🔧 Configuration

All settings live in `.env` (copy `.env.example`). The ones you are most likely to change:

| Setting | What it does |
|---|---|
| `NVIDIA_API_KEY` | **Required.** Your NVIDIA API key. |
| `APP_SECRET_KEY` | **Required.** Signs login sessions. Generated for you by `setup.ps1`. |
| `LLM_MODEL` | The text model (default `nvidia/nemotron-3.5-super-vl-120b-a12b`). |
| `DENSE_EMBEDDING_MODEL` | The embedding model (default `nvidia/nemotron-3.5-embed-1b`). Changing it means re-indexing. |
| `STREAM_ANSWER_TOKENS` | Show answers live as they are written (default `true`). |
| `GROUNDING_SINGLE_CALL` | Check claims in one model call instead of two, which is faster (default `true`). |
| `NVIDIA_MAX_CONCURRENT_REQUESTS` | How many model calls run in parallel. |
| `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` | Optional. Enables "Sign in with GitHub" for private repositories. |
| `JIRA_BASE_URL` / `JIRA_EMAIL` / `JIRA_API_TOKEN` | Optional. Enables the Jira import. |

> **About the models:** the originally specified `nemotron-3-super-120b-a12b` and `llama-nemotron-embed-1b-v2` have
> reached end of life on NVIDIA's hosted API (HTTP 410). CodeMind uses their direct successors, which were verified
> with live requests.

## 🧰 Tech stack

| Layer | Technology |
|---|---|
| **Backend** | Python 3.12, FastAPI, Pydantic, SQLAlchemy 2 + Alembic |
| **AI workflow** | LangGraph 1.3 with a SQLite checkpointer for conversation memory |
| **Models** | NVIDIA NIM hosted API, for text generation and dense embeddings |
| **Search** | Qdrant 1.20 (native binary): dense + sparse BM25 vectors, fused with Reciprocal Rank Fusion |
| **Keyword search** | FastEmbed `Qdrant/bm25`, run locally on the CPU |
| **Database** | SQLite (WAL mode, foreign keys), for app data, code symbols, Git history and the job queue |
| **Parsing** | Tree-sitter, Python `ast`, Docling (PDF/DOCX), markdown-it-py |
| **Background jobs** | A durable SQLite-backed queue and worker (leases, retries, cancellation), with no Redis or Celery |
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript (strict), Tailwind CSS 4 |
| **UI** | Radix UI, Motion, Three.js / React Three Fiber, React Flow, Monaco Editor, Recharts |
| **Frontend data** | TanStack Query, Zustand, React Hook Form + Zod |
| **Testing** | pytest, Vitest, Playwright, axe-core, Lighthouse |

## 📁 Project structure

```
codemind-ai/
├── backend/
│   ├── app/
│   │   ├── api/            REST + Server-Sent Events endpoints
│   │   ├── core/           settings, logging (with secret redaction), security
│   │   ├── database/       SQLite models, sessions and migrations
│   │   ├── ingestion/      scanning, ZIP/Git import, secret scanning, the indexing pipeline
│   │   ├── loaders/        readers for code, docs, PDF, DOCX, config, Git history and issues
│   │   ├── chunking/       code-, document-, config- and history-aware splitting
│   │   ├── embeddings/     NVIDIA dense + local BM25 sparse vectors
│   │   ├── vectorstore/    the Qdrant collection and point writes
│   │   ├── retrieval/      hybrid search, symbols, dependencies, history, repository statistics
│   │   ├── intelligence/   Tree-sitter symbol extraction, call graph, impact analysis
│   │   ├── self_rag/       the LangGraph workflow: state, nodes, prompts, routing
│   │   ├── memory/         conversation checkpoints and summarisation
│   │   ├── integrations/   the NVIDIA, GitHub and Jira clients
│   │   ├── workers/        the background indexing worker
│   │   └── evaluation/     benchmark runner, metrics and LLM judge
│   ├── migrations/         Alembic database migrations
│   └── tests/              pytest suites (unit, integration, security, live)
├── frontend/               Next.js app (see frontend/README.md)
│   └── src/                app routes, components, features, API client, security
├── datasets/
│   ├── demo_repository/    TaskVault, the demo app to try CodeMind on
│   ├── evaluation/         the 150-question benchmark
│   └── fixtures/           public repositories used in import tests
├── docs/                   architecture, API, install, user guide, evaluation, performance
├── deploy/linux/           server setup, systemd services and HTTPS config
└── scripts/                setup, start, test and evaluation scripts
```

## 🧪 Testing

```powershell
# Backend and frontend tests (no NVIDIA calls, no network needed)
powershell -File scripts\run-tests.ps1

# Also run the live NVIDIA integration tests (uses your API key)
powershell -File scripts\run-tests.ps1 -Live

# Full end-to-end scenario against the running app
backend\.venv\Scripts\python.exe scripts\e2e_api.py
```

The suites cover ingestion safety (ZIP Slip, symlinks, secret redaction), chunking, the dependency graph, every
Self-RAG routing path and retry limit, API authorization between users, the job worker, Qdrant hybrid search, and
in the browser: security headers, accessibility and the full import-and-chat flow.

To reproduce the benchmark, import the demo repository and pass its ID (shown in the app's repository settings):

```powershell
backend\.venv\Scripts\python.exe scripts\run_evaluation.py --repository-id <your-repository-id>
```

## 🛡️ Security and privacy

- **Your secrets stay local.** API keys live only in `.env` and are never sent to the browser, written to logs,
  put into prompts or stored in the vector database.
- **Consent before sending private code.** Private repository content is sent to NVIDIA only after you explicitly
  allow it for that repository.
- **Secret redaction.** Keys, tokens and passwords found in your code are masked before indexing. Line numbers are
  preserved, so citations stay accurate. Scanning is pattern-based and best-effort, so it cannot catch every secret.
- **Prompt-injection resistant.** Repository text is always treated as untrusted data, never as instructions.
- **Safe imports.** ZIP extraction blocks path traversal and symlinks; Git URLs are validated against SSRF; uploaded
  code is never executed.
- **Hardened web app.** HttpOnly SameSite=Strict session cookie, CSRF checks, per-request CSP nonces, rate limiting,
  and per-user data isolation.

More: [frontend/SECURITY_REVIEW.md](frontend/SECURITY_REVIEW.md).

## ⚠️ Known limitations

- **It's slower than a plain chatbot.** Self-checking costs about 10–14 model calls per repository question.
  Streaming hides most of the wait, but complex questions can take a minute or more.
- **Long answers can be cut short** at the 2,048-token output limit (`LLM_MAX_OUTPUT_TOKENS`).
- **NVIDIA content screening** occasionally refuses to embed a chunk. Those chunks are skipped and reported as a
  warning, not silently lost.
- **Unauthenticated GitHub imports** are limited by GitHub's rate limit (60 requests per hour), so large public
  repositories may import only part of their issues. Add a token to lift the limit.
- **Not yet tested with real credentials:** GitHub sign-in (OAuth), private GitHub repositories and Jira are
  implemented, but have not been tested with live credentials.
- **Windows only, as tested.** The scripts are PowerShell. The Python and Node code is cross-platform, but other
  operating systems have not been tested.

The full, honest status of every feature is in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).

## 📚 Documentation

| Document | What's inside |
|---|---|
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | A page-by-page guide to every feature |
| [docs/INSTALL_WINDOWS.md](docs/INSTALL_WINDOWS.md) | Detailed installation steps |
| [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) | A guided demo with the TaskVault repository |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Processes, data stores, the indexing pipeline and the 17-node graph |
| [docs/API.md](docs/API.md) | REST and SSE endpoints (interactive docs at http://127.0.0.1:8000/docs) |
| [docs/EVALUATION.md](docs/EVALUATION.md) | Datasets, baselines, metrics and results |
| [docs/PERFORMANCE.md](docs/PERFORMANCE.md) | Streaming, latency, ingestion speed and Lighthouse |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Putting CodeMind online for free: a quick tunnel from your PC, or an Oracle Cloud server |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common problems and fixes |
| [frontend/README.md](frontend/README.md) | Frontend architecture and design system |

## 🙏 Acknowledgements

- **Self-RAG**: Akari Asai, Zeqiu Wu, Yizhong Wang, Avirup Sil and Hannaneh Hajishirzi,
  *Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection* (2023),
  [arXiv:2310.11511](https://arxiv.org/abs/2310.11511).
- [LangGraph](https://github.com/langchain-ai/langgraph), [Qdrant](https://qdrant.tech/),
  [FastEmbed](https://github.com/qdrant/fastembed), [Tree-sitter](https://tree-sitter.github.io/),
  [Docling](https://github.com/docling-project/docling) and [NVIDIA NIM](https://build.nvidia.com/).

<div align="center">

**If CodeMind helped you understand a codebase faster, consider giving it a ⭐**

</div>
