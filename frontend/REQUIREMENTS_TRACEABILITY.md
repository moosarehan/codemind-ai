# Requirements traceability — CodeMind AI frontend

Maps each requirement of the frontend brief (and the frontend parts of the master SRS) to the implementing page /
component, or to a documented backend dependency. Status: **Done** = implemented against the real API;
**Done (no backend)** = UI exists and shows an honest unavailable state because the backend contract is missing;
**Not supported** = backend has no such capability, so the UI does not offer it.

## Pages and routes

| Requirement | Route / file | Status |
|---|---|---|
| Landing page (hero, 3D core, demo, features, RETRIEVE/ISREL/ISSUP/ISUSE explorer, footer) | `/` · `app/(public)/page.tsx`, `features/landing/*` | Done |
| Cinematic split-screen login + register | `/login`, `/register` · `app/(auth)/*`, `features/auth/AuthForm.tsx` | Done |
| Authenticated shell: sidebar, topbar, breadcrumbs, palette, drawer | `app/(workspace)/layout.tsx`, `components/layout/*` | Done |
| Dashboard (real metrics, charts, cards, jobs, conversations, 3D constellation + list) | `/dashboard` | Done |
| Repositories (cards, snapshots, refresh, delete) | `/repositories` | Done |
| Import (ZIP drag-drop with byte progress/cancel, public + private GitHub, branches, history depth, issues, exclusions, Jira key, consent, live pipeline) | `/repositories/import` (`/import` redirects for the OAuth callback) | Done |
| Repository Explorer (virtualized tree, file + symbol search, tabs, Monaco, folding, find, copy, citation highlight, metadata/imports/symbols/tests/commits) | `/explorer` | Done |
| AI Chat (3 panels, conversations grouped/searchable, rename/delete, suggestions, stop, retry, snapshot selector, answer-type badges, evidence panel) | `/chat` | Done |
| Self-RAG reflection dashboard (React Flow of real route, retry loops, node details, timeline, metrics) | `/reflections`, `/reflections/[messageId]` | Done |
| Dependency visualization (2D React Flow, optional 3D, filters, depth, callers/callees, tests, impact, confirmed vs possible vs unresolved) | `/dependencies` | Done |
| Git history (timeline, search, date + file filters, Monaco diff side-by-side/inline, issues/PRs, open file, ask AI, unavailable state) | `/git-history` | Done |
| Evaluation dashboard | `/evaluations` | Done (no backend) — visualizes real `summary.json`/`results.json` files loaded locally; no evaluation API exists |
| Memory (short-term) | `/memory` → Short-term | Done |
| Memory (long-term) | `/memory` → Long-term | Done (no backend) — unavailable state + contract |
| Settings: account, appearance, repository, AI config, integrations, privacy | `/settings` | Done; password change / sessions / account deletion: Not supported by backend |

## Cross-cutting requirements

| Requirement | Implementation | Status |
|---|---|---|
| Next.js App Router, TS strict | `next@16`, `tsconfig.json` (`strict: true`) | Done |
| Tailwind, Radix primitives, Motion, R3F/Drei/Postprocessing, React Flow, Monaco, TanStack Query, Zustand, RHF + Zod, Recharts, Lucide, react-markdown + sanitize | `package.json` (exact pins) | Done (shadcn/ui CLI was not used; components are hand-written on Radix — see THIRD_PARTY_NOTICES) |
| Original logo set + animated logo + favicon | `public/branding/*`, `components/branding/Logo.tsx`, `app/icon.svg` | Done |
| Design tokens, dark/light/system, high-contrast checks | `app/globals.css`, DESIGN_SYSTEM.md | Done |
| Neural Core 3D with sequence, parallax, highlighting, fallback | `components/three/*` | Done |
| Command palette Ctrl/Cmd+K (repos, chats, pages, files, symbols, new chat, settings, theme) | `components/layout/CommandPalette.tsx` | Done |
| Keyboard shortcuts, resizable/collapsible panels, persisted non-sensitive prefs | `AppShell.tsx`, `stores/ui-store.ts`, react-resizable-panels `autoSaveId` | Done |
| Notifications | — | Not supported by backend (toasts are used for in-app results) |
| Streaming: chat (POST SSE via fetch), indexing (job SSE), abort, idle timeout, dedupe, request ids, cleanup, polling fallback | `lib/streaming/sse.ts`, `features/chat/use-chat-stream.ts`, `features/indexing/IndexingPipeline.tsx` | Done. Final answers are delivered whole by the backend after verification; the UI reveals them progressively — not live token streaming. |
| Evidence streaming | Live ISREL grades from `relevance_grader` node events in the evidence panel | Done |
| Reconnect | Job progress falls back to polling `/api/jobs/{id}` if the stream drops; chat is not auto-resent (non-idempotent) — the user can Retry | Done (by design) |
| Secure auth: HttpOnly SameSite=Strict cookie, no tokens in storage, session expiry handling, clear private state on logout | `lib/api/bff.ts`, `lib/api/auth-routes.ts`, `providers/AppProviders.tsx` (`SessionWatcher`), `Clear-Site-Data` on logout | Done |
| CSRF | Origin check + required `x-codemind-csrf` header + SameSite=Strict | Done |
| CSP (nonce, strict-dynamic), frame-ancestors, Referrer-Policy, nosniff, Permissions-Policy, HSTS when HTTPS | `src/proxy.ts`, `next.config.ts` | Done |
| Route protection (usability) + backend authorization | `src/proxy.ts` redirects; every call authorized by FastAPI | Done |
| Safe Markdown (no raw HTML, sanitized, unsafe schemes removed, no images) | `features/chat/Markdown.tsx`, `lib/security/safe-url.ts` | Done |
| No public caching of private pages | `Cache-Control: private, no-store` on pages, `no-store` on API | Done |
| Upload validation (type/size) | Import page (backend still authoritative) | Done |
| Destructive confirmations | ConfirmDialog for repository (type-to-confirm), conversation, memory, integration | Done; account deletion not supported |
| Accessibility (WCAG 2.2 AA target) | Radix dialogs, skip link, labels, focus ring, aria-live, non-colour status, timelines/lists as alternatives | Done; automated axe checks in `e2e/visual.spec.ts` |
| Performance (dynamic 3D/Monaco, DPR caps, instancing, pause hidden, context loss, virtualized tree) | `components/three/*`, `FileTree.tsx` | Done; Lighthouse not run (see IMPLEMENTATION_STATUS.md) |
| Responsive 360–1920 | Drawers/tabs below 1024px, mobile explorer tabs | Done; screenshots via `e2e/visual.spec.ts` |
| Tests: Vitest + RTL, Playwright (functional, security, visual, a11y, WebGL fallback, reduced motion) | `tests/*`, `e2e/*` | See IMPLEMENTATION_STATUS.md for actual results |

## Missing backend contracts (documented, not implemented)

| Feature | Proposed contract |
|---|---|
| Evaluation runs | `GET /api/evaluations`, `GET /api/evaluations/{run}/summary`, `GET /api/evaluations/{run}/results`, `POST /api/evaluations` (admin) |
| Long-term memory | `GET/POST /api/memories`, `PATCH/DELETE /api/memories/{id}`, `PUT /api/memories/settings` |
| Account management | `POST /api/auth/password`, `GET/DELETE /api/auth/sessions`, `DELETE /api/auth/me` |
| Password recovery | `POST /api/auth/password-reset` (+ email delivery) |
| Notifications | `GET /api/notifications` or an SSE channel for job completion |
| Conversation summaries | include `summary` in `GET /api/conversations/{thread_id}` |
| Per-user rate limiting behind the BFF | backend should honour a trusted `X-Forwarded-For` from the BFF (today all browser traffic reaches FastAPI from 127.0.0.1) |


## Change log (2026-12-14, owner request)

- Removed the **Evaluations** and **Memory** pages (routes, sidebar entries and command-palette entries) and the
  read-only model-configuration table from Settings. The Settings card is now **Service status** (health badges and
  the live NVIDIA check). Evaluation results remain available as files (`data/evaluation/runs/`,
  `docs/EVALUATION.md`, `docs/PERFORMANCE.md`). Conversation history is managed from AI Chat (rename, delete, resume).
