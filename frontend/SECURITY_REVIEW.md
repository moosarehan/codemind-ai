# Security review — CodeMind AI frontend

Reviewed 2026-12-14 against the brief's security section, the Next.js authentication, data-security and CSP guides,
and the OWASP Cheat Sheet Series. "Verified" means covered by an automated test that was run and passed (see
IMPLEMENTATION_STATUS.md for exact results).

## Architecture

The browser talks only to the Next.js server (same origin). `src/app/api/[...path]/route.ts` is a thin
Backend-for-Frontend (BFF) that forwards an allow-listed `/api/*` surface to FastAPI and adds `Authorization: Bearer`
from an HttpOnly cookie. FastAPI stays the authority for every authorization decision. Next.js holds no business
logic and makes no model calls.

## Controls

| Area | Control | Where | Verified |
|---|---|---|---|
| Session storage | Opaque FastAPI token in `cm_session`: HttpOnly, SameSite=Strict, Path=/, Max-Age 24 h (matches backend TTL), Secure when `CODEMIND_SECURE_COOKIES=true`. The token is removed from login/register responses. | `lib/api/bff.ts`, `lib/api/auth-routes.ts` | Unit (`tests/bff.test.ts`) and E2E (`security.spec.ts`: cookie flags; no token in `document.cookie`, localStorage or sessionStorage) |
| Session expiry | A FastAPI 401 clears the cookie; the client drops all cached data and redirects to `/login?expired=1`. | `bff.ts`, `providers/AppProviders.tsx` | Code review |
| Logout | Revokes the backend session, clears the cookie, sends `Clear-Site-Data: "cache","storage"`, and clears the TanStack Query cache and stored ids. | `auth-routes.ts`, `features/auth/use-auth.ts` | E2E (logout test) |
| CSRF | State-changing requests need a same-origin `Origin` (or `Sec-Fetch-Site: same-origin`) **and** the custom `x-codemind-csrf: 1` header; plus SameSite=Strict. | `checkCsrf` in `bff.ts` | Unit and E2E (cross-origin → 403, missing header → 403, valid → 201) |
| Route protection | `src/proxy.ts` redirects unauthenticated visits to workspace routes (usability only). | `proxy.ts` | E2E |
| Authorization / IDOR | Every resource id goes to FastAPI, which enforces workspace, repository, thread and snapshot membership (404 for others). Client-side ids are hints only. | backend | E2E (second user gets 404 for another user's workspace and repositories, a foreign thread, and a file path-traversal attempt) |
| Proxy surface | Only allow-listed roots are forwarded; `..`, `.` and backslash segments are rejected; `/docs` and `/openapi.json` are not exposed. Only a fixed set of request and response headers is forwarded (no cookies sent upstream). | `api/[...path]/route.ts`, `bff.ts` | E2E |
| XSS — Markdown | react-markdown with `skipHtml` (raw HTML never rendered), `rehype-sanitize` (GitHub schema) **before** highlighting, URL allow-list (http/https/mailto/in-page/relative), images not rendered, external links `rel="noopener noreferrer nofollow"`. No `dangerouslySetInnerHTML` anywhere (ESLint `react/no-danger: error`). | `features/chat/Markdown.tsx`, `lib/security/safe-url.ts` | Unit (`<script>`, `<img onerror>`, `<iframe>`, `javascript:` links, images) |
| XSS — code | Repository code is shown only in read-only Monaco (`readOnly`, `domReadOnly`, links disabled). Nothing from a repository is evaluated. Evaluation-result files are parsed with `JSON.parse` only. | `features/explorer/CodeViewer.tsx` | Code review |
| External links | GitHub "open" links are rendered only for `https://github.com` URLs; post-login redirects accept only same-app paths. | `safe-url.ts` | Unit |
| CSP | Per-request nonce, `script-src 'self' 'nonce-…' 'strict-dynamic'` (plus `'unsafe-eval'` only in `next dev`), `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`, `frame-ancestors 'none'`, `frame-src 'none'`, `connect-src 'self'`, `worker-src 'self' blob:` (Monaco), `upgrade-insecure-requests` in production. `style-src` allows `'unsafe-inline'` because Monaco and Motion set inline styles; styles cannot execute script. | `src/proxy.ts` | E2E (header present); the browser console showed no CSP violations on the landing page, 3D scenes included |
| Other headers | `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`, `Cross-Origin-Opener-Policy: same-origin`, a restrictive `Permissions-Policy`, HSTS when secure cookies are on, no `X-Powered-By`. | `next.config.ts` | E2E |
| Caching | Pages: `Cache-Control: private, no-store`. API: `no-store, no-transform`. All workspace pages are dynamic (never statically generated). Private data stays in memory; nothing is persisted with a query-persistence plugin. | `proxy.ts`, `bff.ts`, `(workspace)/layout.tsx` | E2E (header) |
| Secrets | No `NEXT_PUBLIC_` variables. Server env is validated with Zod. NVIDIA, GitHub, Jira and database credentials never reach the frontend. The GitHub token typed on the import page goes straight to FastAPI, which encrypts it, and is cleared from the input. | `config/server-env.ts` | Code review |
| Third-party requests | No CDN scripts. Monaco is self-hosted from `/monaco` (copied from node_modules). Fonts are self-hosted. 3D textures are procedural. No analytics. | `scripts/copy-monaco.mjs` | CSP `connect-src 'self'` with no violations |
| Uploads | Client-side `.zip` and 100 MB checks for fast feedback only. FastAPI enforces the real checks (ZIP Slip, symlinks, expansion limits, secret detection). Uploads use same-origin XHR with the CSRF header. | `repositories/import/page.tsx` | E2E full flow (upload and index) |
| Destructive actions | Confirmation dialogs for repository (type the name to confirm), conversation, conversation memory and integration deletion. Success is shown only after the backend responds. | `components/ui/overlays.tsx` | Code review |
| OAuth | Uses the backend's GitHub OAuth flow (server-side state and token exchange). The frontend only redirects to the URL the backend returns. The backend does not implement PKCE (it is a confidential client using a client secret). | backend | Not live-tested (no OAuth app credentials) |

## Findings and residual risks

1. **npm audit: 1 high and 1 moderate**, both from `dompurify` bundled inside `monaco-editor@0.58.0` (GHSA-qm7q-q8h9-jg8q,
   GHSA-hrxw-jjj6-2g2j). Both concern DOMPurify's `SAFE_FOR_TEMPLATES` mode with re-parsed output; CodeMind does not
   call DOMPurify. The only offered fix downgrades Monaco to 0.53 (semver-major), so it was not applied. Re-check
   when Monaco updates.
2. **Rate limiting behind the BFF:** FastAPI's per-IP limits now see every browser as 127.0.0.1. Per-user limits
   still apply where the backend keys by user. Proposed fix: have the backend trust `X-Forwarded-For` from the BFF.
3. **`style-src 'unsafe-inline'`** is needed by Monaco and Motion. Script injection is still blocked by the nonce
   policy.
4. **Stopping a chat** aborts the browser stream and the BFF's upstream request; the backend may still finish and
   store the answer. No unverified draft is ever shown.
5. **Password reset, session management and account deletion** are not offered because the backend has no endpoints
   for them.
