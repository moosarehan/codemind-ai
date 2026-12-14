# Frontend implementation status — CodeMind AI (Next.js)

Last verified: 2026-12-14, against the **production build** (`npm run build` + `npm run start` on :5173) with the real
stack running (FastAPI :8000, SQLite worker, native Qdrant, live NVIDIA endpoints). Browser tests used the installed
Microsoft Edge through Playwright.

The previous Vite frontend is backed up (source and config only) at `data/backups/frontend-vite-2026-12-14/`.

## Test results (actual)

| Check | Result | Evidence |
|---|---|---|
| TypeScript (`tsc --noEmit`, strict) | **0 errors** | — |
| ESLint (`eslint .`, next + React Compiler rules) | **0 problems** (counted from JSON output) | see "Lint note" |
| Production build (`next build`, Turbopack) | **Succeeds**; 21 routes, all workspace routes dynamic | `data/e2e/next-build8.log` |
| Vitest + RTL | **27/27 pass** (security/XSS, safe URLs, CSRF + cookie BFF, SSE parser, citation targets, answer classification, diff conversion, 3D fallbacks) | `data/e2e/vitest-final.log`, `data/e2e/final-regression.log` |
| Playwright security | **7/7 pass**: redirect when logged out; nonce CSP + headers; HttpOnly SameSite=Strict cookie with no token in JS/storage; CSRF (cross-origin and missing header → 403); BFF allow-list; cross-user 404s; logout clears session | `data/e2e/final-regression.log` |
| Playwright visual / a11y | **9/9 pass**: public pages at 1440/1024/768/390 px with no horizontal overflow; axe (WCAG 2.0/2.1/2.2 A+AA) finds no serious/critical issues on public pages; WebGL-unavailable fallback; reduced-motion fallback; live WebGL canvas | screenshots in `data/e2e/screenshots/` |
| Playwright workspace pages with a real indexed repository | **Pass**: 11 pages at desktop and mobile, no overflow, no serious axe violations (Monaco, React Flow and the canvas are excluded from axe) | same |
| Playwright full flow | **Pass (≈3–5 min)**: register → ZIP upload → live SSE indexing → general question ("General knowledge" badge) → repository question with sources → citation opens the explorer with the cited lines highlighted → follow-up → reflection report (graph and timeline) → dependency graph + symbol impact → Git history with Monaco diff → log out → log in → resume the conversation (3 answers) | `data/e2e/pw-app.log` |

### Defects found by these tests and fixed

1. Button `asChild` passed two children to Radix `Slot`, which crashed Dashboard, Repositories and Chat after login.
2. Faded (opacity) list items had 2.95:1 text contrast; links on Settings were identified by colour only.
3. White text on the primary violet gradient was 4.23:1 → darker gradient (5.70–6.29:1); danger button and light-theme cyan corrected.
4. Naive UTC timestamps from FastAPI were parsed as local time ("5 hours ago" for new items).
5. An intentional logout was treated as an expired session (the user was sent back to the old page with `expired=1`).
6. View toggles used Tabs without panels (invalid `aria-controls`) → replaced with a radiogroup `Segmented` control.
7. The Neural Core shell saturated to a solid cyan blob → reduced shader gain and bloom.
8. The module dependency overview opened zoomed far out → squarer grid.
9. Lint: state set inside effects (chat, explorer, scene support, answer reveal) and a ref written during render were refactored.

### Lint note

The React Compiler rule `react-hooks/immutability` is turned off **only** for `src/components/three/**`. React Three
Fiber's documented pattern mutates Three.js objects inside `useFrame` callbacks, which run outside React rendering.
Every other rule applies to the whole codebase.

An earlier progress message said lint was clean before it had actually completed; the full run then reported 15
errors and 3 warnings, which are all resolved above.

## Implemented (see REQUIREMENTS_TRACEABILITY.md for the full mapping)

Landing page, cinematic login/register, authenticated shell (collapsible sidebar, breadcrumbs, Ctrl/Cmd+K palette,
keyboard "g" shortcuts, mobile drawer), dashboard, repositories, import (ZIP with byte progress/cancel, public and
private GitHub, consent), live indexing pipeline over SSE with polling fallback, explorer (virtualized tree, Monaco,
tabs, citation highlighting, file inspector), three-panel chat (streamed workflow trace, live ISREL grades, answer-type
badges, evidence panel, snapshot switching), reflection dashboard (React Flow graph of the executed route, retry
loops, node detail, timeline), dependencies (2D React Flow and 3D, filters, impact), Git history (Monaco diff
split/inline, filters, issues/PRs, "ask AI"), evaluations (local result files), memory (short-term), settings.
Original logo set, design tokens with dark/light/system themes, Neural Core 3D scene with fallbacks, Motion system,
secure BFF with CSP.

## Round 3 (2026-12-14): streaming, latency, public GitHub, Lighthouse

See `docs/PERFORMANCE.md` for full numbers. On the final build: Playwright **17/17** (the full flow now also asserts
the live "Draft · not yet verified" token stream) plus the public GitHub import test **1/1**, Vitest **27/27**,
type check and lint **0**. Lighthouse 13.8 in Edge: desktop 88–100, mobile 77–89, accessibility 100 everywhere.

## Not done / limitations (honest)

- **No backend APIs** for evaluation runs, long-term memory, notifications, password reset, password change, session
  list or account deletion. The UI shows clearly labelled unavailable states and the proposed contracts. The
  evaluation page charts real `summary.json` / `results.json` files the user loads from disk.
- **Answer streaming**: the model's tokens stream live into a draft labelled "not yet verified". The verified answer
  replaces it after the Self-RAG checks (see docs/PERFORMANCE.md).
- **Not exercised**: GitHub OAuth, private GitHub import and Jira (no credentials available). The public GitHub
  import through the UI is tested and passing.
- **Lighthouse** was measured on one machine; scores vary by about ±10 between runs. Phones with "Auto" 3D quality
  show the static Neural Core image.
- **Design research** was done from DOM/computed styles because the browser pane was hidden; animations of the
  reference sites were not observed. github.com, Aceternity, Magic UI and shadcn were not visited.
- **Saved panel sizes**: react-resizable-panels v4 changed its persistence API, so chat/explorer panel widths are
  not remembered (sidebar collapse, theme, motion and 3D quality are).
- **npm audit**: 1 high + 1 moderate in `dompurify` bundled by `monaco-editor` (`SAFE_FOR_TEMPLATES` mode, not used by
  this app). The only offered fix downgrades Monaco; not applied. See SECURITY_REVIEW.md.
- **Performance on this machine** (8 GB RAM, HDD, Defender scanning): the first production build took about 40 min;
  cached rebuilds take 1–17 min. Vitest takes about 17 min, almost all of it module loading.


## Change log (2026-12-14, owner request)

- Removed the **Evaluations** and **Memory** pages (routes, sidebar entries and command-palette entries) and the
  read-only model-configuration table from Settings. The Settings card is now **Service status** (health badges and
  the live NVIDIA check). Evaluation results remain available as files (`data/evaluation/runs/`,
  `docs/EVALUATION.md`, `docs/PERFORMANCE.md`). Conversation history is managed from AI Chat (rename, delete, resume).
