# CodeMind AI — user guide and feature checklist

Open **http://localhost:5173** (Qdrant, the API, the worker and the frontend must be running; `scripts\start-all.ps1`
starts them). Each section says what the feature is, how to use it, and how to check that it works.
A ready-made test repository is at `data\demo\taskvault.zip`.

---

## 1. Landing page (`/`)

| Feature | How to check |
|---|---|
| 3D Neural Core | Hero section on the right: a glowing core with rings, orbiting code cards and data streams. Move the mouse: the scene tilts and nearby nodes light up. |
| Feature overview | Scroll to **Capabilities**: 8 cards (Repository Intelligence, Self-RAG, Evidence-Backed Answers, Git History, Dependencies, Persistent Conversations, Reflection and Evaluation, Security). |
| Product walkthrough | **From ZIP to cited answer**: an animated pipeline plays when scrolled into view. It is marked **Illustrative example data**. |
| Self-RAG explorer | **Four reflection checkpoints**: click RETRIEVE, ISREL, ISSUP and ISUSE, or use the arrow keys. Each shows an animated diagram and an explanation. The 3D panel beside it plays the concept loop with the caption *"Conceptual animation · not live computation"*. |
| Navigation | Top links (How it works, Features, Self-RAG, Security) scroll to each section. **Get started** opens Register; **Sign in** opens Login. |

## 2. Register and sign in (`/register`, `/login`)

1. Click **Get started**. Enter a display name, an email and a password of at least 10 characters with letters and digits.
2. **Check validation:** submit an empty form or a short password. Red messages appear under the fields.
3. **Check the show-password toggle:** click the eye icon.
4. Click **Register**. You land on the **Dashboard**.
5. **Check wrong credentials:** log out, then sign in with a wrong password. You get *"Incorrect email or password."*
6. On a large screen the right half shows the live 3D Neural Core with labels (Code Intelligence, Adaptive Retrieval, Evidence Verification, Self-Reflection).
7. **Check protection:** while logged out, open `http://localhost:5173/dashboard` directly. You are sent to the login page.

## 3. App layout (all pages after login)

| Part | How to check |
|---|---|
| Sidebar | Workspace selector (**+** creates a new workspace), repository selector, **New chat**, links to all pages (Dashboard, Repositories, AI Chat, Repository Explorer, Dependencies, Git History, Reflections, Settings), **Recent conversations**. Click the **«** button to collapse it; the choice is remembered. |
| Account menu | Bottom-left avatar: switch **Dark / Light / System** theme, open Settings, **Log out**. |
| Top bar | Breadcrumbs, current repository, branch and indexed commit, and an indexing status badge (**Ready** or **Indexing NN%**). |
| Command palette | Press **Ctrl + K** or click the search box. Type to find pages, repositories, conversations, files (type part of a file name) and symbols (type at least 2 letters of a function name). Actions: New chat, Import repository, Toggle theme, Open settings. |
| Keyboard shortcuts | Outside a text box press **g** then **d** (Dashboard), **c** (Chat), **e** (Explorer), **h** (Git history), **r** (Repositories) or **s** (Settings). |
| Mobile | Narrow the window below about 768 px: the sidebar becomes a ☰ drawer, and Chat and Explorer switch to tabs and drawers. |

## 4. Import a repository (`/repositories/import`)

Open **Import repository**, from the Dashboard or the sidebar.

**A. ZIP upload**
1. Drag `data\demo\taskvault.zip` onto the box, or click **Choose file**.
2. **Check validation:** pick a non-ZIP file. You get *"Only .zip archives are accepted."*
3. Tick **I authorize sending this repository's content … to the configured NVIDIA model service**. Import is blocked without it.
4. Click **Import and index**. An upload % bar appears, then the **live indexing pipeline**:
   10 steps (Repository imported → Files discovered → … → Snapshot verified and published), a progress bar fed by the
   worker over Server-Sent Events (labelled *Live (Server-Sent Events)*), and an expandable **Worker event log**.
5. **Check cancellation (optional):** **Cancel indexing** stops the job.
6. When it shows **Succeeded**, click **Open repository** or **Go to chat**.

**B. Public GitHub**
1. Choose the **Public GitHub** tab and enter, for example, `https://github.com/encode/httpx`.
2. Click **Load branches**, choose a branch, and optionally set **History depth**.
3. Keep **Import GitHub issues and pull requests** ticked, tick the consent box, and click **Import and index**.
4. **Check:** indexing completes. A warning may say the GitHub API budget was low; without a token GitHub allows 60
   requests per hour, so some issue details are skipped.

**C. Private GitHub** (needs a GitHub token, or OAuth configured in `.env`)
1. Choose the **Private GitHub** tab and paste a read-only fine-grained token, then click **Save token**. Or use
   **Connect with GitHub OAuth** if it appears.
2. Select the stored credential, load branches, and import as above. *(Not yet tested against GitHub.)*

## 5. Dashboard (`/dashboard`)

| Feature | How to check |
|---|---|
| Live counts | Repositories, indexed files, chunks, symbols, commits and conversations match what you imported. |
| Index composition chart | Bars for files, symbols and chunks per repository; hover for values. |
| Repository constellation (3D) | Each repository is a node sized by its chunk count. Click a node to open the repository. **Hide 3D** switches to the list below. |
| Repository cards | Status badge and counts. **Open**, **Chat**, and the **⋯** menu with **Refresh index**, **Git history** and **Delete repository**. |
| Recent conversations / indexing jobs | Click a conversation to resume it; jobs show status and attempts. |

## 6. Repositories (`/repositories`)

- Select a repository in the sidebar to see its **Snapshots** table: commit, status, file, chunk and symbol counts,
  embedding model, and published time. The active snapshot is marked.
- **Refresh index:** for a ZIP repository, upload a newer ZIP. Only changed files are re-processed (incremental
  indexing). **Force a full re-index** rebuilds everything.
- **Delete:** **⋯ → Delete repository**. You must type the repository name. This removes files, vectors, conversations and checkpoints.

## 7. Repository Explorer (`/explorer`)

1. Left: the file tree. Click folders to expand, or use the arrow keys and Enter. Type in **Filter files…**.
2. Click a file. It opens read-only in the code viewer (Monaco) with syntax highlighting, line numbers and folding.
   **Ctrl + F** searches inside the file, and **Copy** copies it.
3. Opening several files creates **tabs** at the top.
4. **Search symbols…**: type `login_user`, click a result, and the file opens at that function with the lines highlighted.
5. Right panel: category, language, size, parse status, **Symbols** (click to jump; **deps** opens the dependency
   graph), **Imports**, **Related tests**, and **Commits touching this file** (click to open in Git History).
6. The `.env` file and detected secrets are never shown; a notice reports redacted values.

## 8. AI Chat (`/chat`), the main feature

Layout: conversations on the left, the chat in the middle, and **Evidence and Self-RAG inspection** on the right
(toggle it with the panel icon in the chat header).

**Check each behaviour:**

| Try this | What you should see |
|---|---|
| Click a **suggested question**, or type *"What is dependency injection?"* | A live workflow trace (Validating request → Determining retrieval requirement → Answering from general knowledge…). The answer gets a **General knowledge** badge, has no citations, and **retrieval skipped** shows in the evidence panel. |
| *"Where is authentication implemented in this repository?"* | The trace shows Searching repository → Evaluating evidence relevance → … A yellow **Draft · not yet verified** box fills with text as the model writes, then is replaced by the verified answer with a **Repository-grounded** badge, **[1] [2]** citation buttons and a **Sources** list. |
| Click a citation number or source | The Explorer opens at that exact file and line range, highlighted, at the snapshot the answer used. |
| Follow-up: *"Which tests cover it?"* | It understands "it" from the previous turn (contextualization) and cites test files. |
| *"Why was the token validation function changed?"* | Uses Git commits and issues; separates the documented reason from inference. |
| *"Does this project use Redis?"* (something that doesn't exist) | An **Insufficient evidence** answer that says it isn't found, instead of inventing it. |
| **Stop** while an answer is running | The run is cancelled; no unverified answer is saved. |
| **Retry** (circular arrow) | Re-asks your last question. |
| **Inspect evidence** under an answer | The right panel shows retrieval sources, cited evidence with code snippets, relevance grades (kept or rejected, with reasons), grounding claims, usefulness feedback and limitations. |
| **Snapshot** dropdown in the chat header | Pins the conversation to an older or newer index version; a notice warns when you're on an older one. |
| Conversation list | Search, rename (pencil) and delete (bin) conversations. Conversations are grouped by repository. |
| Resume | Log out, log back in, and open the conversation from the sidebar or Dashboard. The full history is there, and it survives server restarts. |

Answer badges: **General knowledge**, **Repository-grounded**, **Partially supported**, **Insufficient evidence**, **Failed**.

## 9. Reflections (`/reflections`, or "Reflection report" under any answer)

- Pick a conversation, then an answer. The report shows:
  - **Metrics:** retrieval required or skipped, retrieved/relevant/rejected counts, sufficiency, grounding (ISSUP),
    usefulness (ISUSE x/5), retries, LLM calls, tokens, latency, model.
  - **Executed LangGraph workflow:** the real graph, with the route this answer took highlighted, animated edges, and
    **×N** on nodes visited more than once (retry loops). Click a node for what it decided. Switch to **Timeline** for
    a step-by-step list.
  - **Decision summaries, ISREL grades table, ISSUP claims, ISUSE feedback, model usage per node.**
- **Check:** a general question shows the short direct-generation route; a repository question shows the retrieval
  and verification route.

## 10. Dependencies (`/dependencies`)

1. Opens on the **Module import overview** (2D graph). Zoom with the mouse wheel, drag to pan, and use the
   bottom-left controls and the minimap.
2. Search a symbol (for example `login_user`) and click it. The graph centres on it, with callers on the left and
   callees on the right.
3. The left panel lists **Callers**, **Callees**, **Related tests** and **Potential impact of a change**
   (confirmed vs possible, and exposed API routes).
4. Change **Depth** (1–3), toggle **relationship types**, and toggle **Resolution** (confirmed, possible, unresolved:
   solid, dashed and dotted lines).
5. Switch **View** to **3D** to see modules as spatial clusters; drag to rotate and click a node to select it.
6. Click the file link under the symbol name to open its source.

## 11. Git History (`/git-history`)

1. Commit timeline on the left. Filter with **Search commits** (message, SHA, author) and the **From / To** dates.
2. Click a commit to see its message, SHA, author, date, parents and related issues and PRs, plus a **Monaco diff**
   for each changed file. Switch between **Side by side** and **Inline**, and filter the changed files.
3. Click a changed file name to open it in the Explorer.
4. **Ask AI about this commit** pre-fills a chat question.
5. The **Issues & PRs** tab lists imported issues and pull requests with linked commits.
6. A ZIP uploaded without `.git` shows a clear **Git history is unavailable** notice; commits are never invented.

## 12. Settings (`/settings`)

| Section | What to check |
|---|---|
| Account | Your name, email and role. |
| Appearance | Theme (Dark, Light, System), Motion (System, Full, Reduced: *Reduced* replaces 3D with still images), 3D quality (Auto, Low, Medium, High), and whether the dashboard shows the 3D constellation. |
| Repository settings | Links to repository management; the snapshot retention rule. |
| Service status | Service health badges (SQLite, Qdrant, checkpointer, configuration, NVIDIA). **Run live NVIDIA check** pings the real NVIDIA models. API keys are never shown. |
| Integrations | GitHub OAuth and Jira status, and stored GitHub credentials with **Disconnect**. |
| Privacy & data | What is sent to NVIDIA, secret redaction, and what deletion removes. |

## 13. Security and quality checks you can try

- Log out and press the browser Back button. Private pages reload to the login page.
- Open DevTools (F12) → Application. There's no token in Local Storage or Session Storage, and the `cm_session`
  cookie is **HttpOnly**.
- Ask the chat something that would make it return HTML or `<script>`. It is shown as plain text, never executed.
- Try **Reduced** motion in Settings, or turn off WebGL. The site still works with static images.
- Resize to phone width. Every page remains usable without sideways scrolling.

## Known limitations (expected, not bugs)

- Answers take roughly 10–60 s on this machine; general questions about 8 s.
- GitHub sign-in, private repositories and Jira are built but not yet tested (they need credentials).
- No password reset or change, account deletion or notifications (the backend doesn't have them).
- The Evaluations and Memory pages were removed at the owner's request (2026-12-14). Evaluation results remain in `data/evaluation/runs/` and `docs/EVALUATION.md`; conversations are managed from AI Chat.
- Each answer shows a **Draft · not yet verified** box first. That is intentional: the final answer appears only after the checks finish.
