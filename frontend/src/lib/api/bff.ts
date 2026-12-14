import "server-only";
import { cookies } from "next/headers";
import { NextResponse, type NextRequest } from "next/server";
import { serverEnv } from "@/config/server-env";
import { CSRF_HEADER, SESSION_COOKIE, SESSION_MAX_AGE_SECONDS } from "@/lib/auth/constants";

/**
 * Backend-for-Frontend helpers. The browser never sees the FastAPI bearer token: it lives in an HttpOnly,
 * SameSite=Strict cookie, and this server attaches it as `Authorization: Bearer` when forwarding.
 */

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);
const FORWARD_REQUEST_HEADERS = ["content-type", "accept", "last-event-id", "x-request-id"];
const FORWARD_RESPONSE_HEADERS = ["content-type", "content-disposition", "retry-after", "x-request-id"];

export function jsonError(status: number, code: string, message: string) {
  return NextResponse.json({ error: { code, message } }, { status, headers: { "Cache-Control": "no-store" } });
}

/** CSRF defence for cookie-authenticated requests: same-origin check + required custom header. */
export function checkCsrf(req: NextRequest): NextResponse | null {
  if (SAFE_METHODS.has(req.method)) return null;
  const origin = req.headers.get("origin");
  const host = req.headers.get("x-forwarded-host") ?? req.headers.get("host");
  const fetchSite = req.headers.get("sec-fetch-site");
  let sameOrigin = false;
  if (origin) {
    try {
      sameOrigin = new URL(origin).host === host;
    } catch {
      sameOrigin = false;
    }
  } else {
    sameOrigin = fetchSite === "same-origin";
  }
  if (!sameOrigin) return jsonError(403, "csrf_origin", "Cross-origin request rejected");
  if (req.headers.get(CSRF_HEADER) !== "1") return jsonError(403, "csrf_header", "Missing CSRF header");
  return null;
}

export async function sessionToken(): Promise<string | undefined> {
  return (await cookies()).get(SESSION_COOKIE)?.value;
}

export function setSessionCookie(res: NextResponse, token: string) {
  res.cookies.set(SESSION_COOKIE, token, {
    httpOnly: true,
    secure: serverEnv.secureCookies,
    sameSite: "strict",
    path: "/",
    maxAge: SESSION_MAX_AGE_SECONDS,
  });
}

export function clearSessionCookie(res: NextResponse) {
  res.cookies.set(SESSION_COOKIE, "", { httpOnly: true, secure: serverEnv.secureCookies, sameSite: "strict", path: "/", maxAge: 0 });
}

/** Forward a browser request to FastAPI, streaming both bodies (uploads and Server-Sent Events). */
export async function forward(req: NextRequest, backendPath: string): Promise<NextResponse> {
  const csrf = checkCsrf(req);
  if (csrf) return csrf;
  const token = await sessionToken();
  const headers = new Headers();
  for (const h of FORWARD_REQUEST_HEADERS) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }
  if (token) headers.set("authorization", `Bearer ${token}`);
  const url = `${serverEnv.apiUrl}${backendPath}${req.nextUrl.search}`;
  const hasBody = !SAFE_METHODS.has(req.method);
  let upstream: Response;
  try {
    upstream = await fetch(url, {
      method: req.method,
      headers,
      body: hasBody ? req.body : undefined,
      // Required by undici when streaming a request body.
      ...(hasBody ? { duplex: "half" } : {}),
      signal: req.signal,
      cache: "no-store",
      redirect: "manual",
    } as RequestInit);
  } catch (err) {
    if (req.signal.aborted) return jsonError(499, "client_closed", "Request cancelled");
    return jsonError(502, "backend_unreachable", "The CodeMind API is not reachable. Is it running?");
  }
  const out = new Headers({ "Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no" });
  for (const h of FORWARD_RESPONSE_HEADERS) {
    const v = upstream.headers.get(h);
    if (v) out.set(h, v);
  }
  const res = new NextResponse(upstream.status === 204 ? null : upstream.body, { status: upstream.status, headers: out });
  // An expired or revoked session: drop the cookie so the UI returns to the sign-in page.
  if (upstream.status === 401 && token) clearSessionCookie(res);
  return res;
}
