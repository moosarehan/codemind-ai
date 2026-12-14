# CodeMind AI — frontend (Next.js)

Premium developer-intelligence UI for the CodeMind Self-RAG backend. Next.js (App Router) is the frontend plus a thin,
secure Backend-for-Frontend; **FastAPI remains the authoritative backend and LangGraph runs all AI workflows.**

```
browser ──(same origin, HttpOnly cookie, CSRF header)──▶ Next.js :5173 ──(Authorization: Bearer)──▶ FastAPI :8000
                                                          └─ /api/* proxy, login/logout cookie handling, CSP
```

## Native Windows setup (no Docker)

Prerequisites: Node.js 24+, npm 11+, Microsoft Edge (for Playwright), and the backend set up per `../docs/INSTALL_WINDOWS.md`.

```powershell
cd E:\CODE-MIND\frontend
npm ci
copy .env.example .env.local   # optional; defaults work for local development
```

`.env.local` (server-only — there are **no** `NEXT_PUBLIC_` variables, nothing secret reaches the browser):

| Variable | Default | Meaning |
|---|---|---|
| `CODEMIND_API_URL` | `http://127.0.0.1:8000` | FastAPI base URL used by the BFF |
| `CODEMIND_SECURE_COOKIES` | `false` | `true` when served over HTTPS (Secure cookie + HSTS) |

## Run

Start Qdrant, the API and the worker first (`..\scripts\start-all.ps1` starts everything), then:

```powershell
npm run dev        # http://localhost:5173 (copies Monaco to public/monaco first)
npm run build      # production build
npm run start      # serve the production build on :5173
```

## Test

```powershell
npm run typecheck
npm run lint
npm test                                              # Vitest + React Testing Library
npx playwright test e2e/security.spec.ts e2e/visual.spec.ts   # needs the stack running; uses installed Edge
npx playwright test e2e/app.spec.ts                   # full flow incl. real ZIP indexing (long)
```

Screenshots from `e2e/visual.spec.ts` are written to `..\data\e2e\screenshots\`.

## Structure

```
src/app/(public)        landing page            src/components/three     Neural Core + 3D scenes
src/app/(auth)          login / register        src/components/layout    shell, sidebar, topbar, palette
src/app/(workspace)     all authenticated pages src/components/ui        primitives (Radix-based)
src/app/api             BFF route handlers      src/features/*           page features (chat, explorer, …)
src/proxy.ts            CSP nonce + route guard src/lib/{api,streaming,security}
```

## Documents

DESIGN_RESEARCH.md · DESIGN_SYSTEM.md · REQUIREMENTS_TRACEABILITY.md · SECURITY_REVIEW.md · THIRD_PARTY_NOTICES.md ·
IMPLEMENTATION_STATUS.md (actual test results and limitations).
