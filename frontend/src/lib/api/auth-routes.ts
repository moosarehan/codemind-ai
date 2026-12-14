import "server-only";
import { NextResponse, type NextRequest } from "next/server";
import { serverEnv } from "@/config/server-env";
import { checkCsrf, clearSessionCookie, jsonError, sessionToken, setSessionCookie } from "@/lib/api/bff";

/** Login/register: call FastAPI, move the bearer token into the HttpOnly cookie, return only non-secret data. */
export async function authenticate(req: NextRequest, kind: "login" | "register") {
  const csrf = checkCsrf(req);
  if (csrf) return csrf;
  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return jsonError(400, "invalid_json", "Invalid request body");
  }
  let upstream: Response;
  try {
    upstream = await fetch(`${serverEnv.apiUrl}/api/auth/${kind}`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    return jsonError(502, "backend_unreachable", "The CodeMind API is not reachable. Is it running?");
  }
  const data = await upstream.json().catch(() => null);
  if (!upstream.ok || !data?.access_token) {
    return NextResponse.json(data ?? { error: { code: "auth_failed", message: "Authentication failed" } },
      { status: upstream.ok ? 502 : upstream.status, headers: { "Cache-Control": "no-store" } });
  }
  const { access_token: token, token_type: _t, ...safe } = data;
  const res = NextResponse.json(safe, { status: upstream.status, headers: { "Cache-Control": "no-store" } });
  setSessionCookie(res, token);
  return res;
}

export async function logout(req: NextRequest) {
  const csrf = checkCsrf(req);
  if (csrf) return csrf;
  const token = await sessionToken();
  if (token) {
    try {
      await fetch(`${serverEnv.apiUrl}/api/auth/logout`, {
        method: "POST",
        headers: { authorization: `Bearer ${token}` },
        cache: "no-store",
      });
    } catch {
      /* the cookie is cleared regardless; the backend session then simply expires */
    }
  }
  const res = new NextResponse(null, { status: 204, headers: { "Cache-Control": "no-store", "Clear-Site-Data": '"cache", "storage"' } });
  clearSessionCookie(res);
  return res;
}
