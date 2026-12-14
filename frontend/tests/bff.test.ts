import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { checkCsrf } from "@/lib/api/bff";
import { authenticate } from "@/lib/api/auth-routes";

const req = (method: string, headers: Record<string, string>, body?: unknown) =>
  new NextRequest("http://localhost:5173/api/x", { method, headers: { host: "localhost:5173", ...headers }, body: body ? JSON.stringify(body) : undefined });

describe("CSRF protection for cookie-authenticated requests", () => {
  it("lets safe methods through", () => {
    expect(checkCsrf(req("GET", {}))).toBeNull();
  });
  it("rejects cross-origin state-changing requests", async () => {
    const r = checkCsrf(req("POST", { origin: "https://evil.example", "x-codemind-csrf": "1" }));
    expect(r?.status).toBe(403);
    expect((await r!.json()).error.code).toBe("csrf_origin");
  });
  it("requires the custom CSRF header even from the same origin", async () => {
    const r = checkCsrf(req("DELETE", { origin: "http://localhost:5173" }));
    expect(r?.status).toBe(403);
    expect((await r!.json()).error.code).toBe("csrf_header");
  });
  it("accepts same-origin requests with the header", () => {
    expect(checkCsrf(req("POST", { origin: "http://localhost:5173", "x-codemind-csrf": "1" }))).toBeNull();
  });
});

describe("login BFF", () => {
  afterEach(() => vi.restoreAllMocks());
  it("moves the bearer token into an HttpOnly SameSite=Strict cookie and never returns it", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ access_token: "secret-token-123", token_type: "bearer", user: { id: "u", email: "a@b.co" } }), { status: 200, headers: { "content-type": "application/json" } }));
    const res = await authenticate(req("POST", { origin: "http://localhost:5173", "x-codemind-csrf": "1", "content-type": "application/json" }, { email: "a@b.co", password: "x" }), "login");
    const body = await res.json();
    expect(JSON.stringify(body)).not.toContain("secret-token-123");
    expect(body.user.email).toBe("a@b.co");
    const cookie = res.headers.get("set-cookie") ?? "";
    expect(cookie).toContain("cm_session=secret-token-123");
    expect(cookie.toLowerCase()).toContain("httponly");
    expect(cookie.toLowerCase()).toContain("samesite=strict");
    expect(res.headers.get("cache-control")).toBe("no-store");
  });
  it("passes backend authentication errors through without setting a cookie", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ error: { code: "http_401", message: "Invalid email or password" } }), { status: 401 }));
    const res = await authenticate(req("POST", { origin: "http://localhost:5173", "x-codemind-csrf": "1" }, { email: "a@b.co", password: "bad" }), "login");
    expect(res.status).toBe(401);
    expect(res.headers.get("set-cookie")).toBeNull();
  });
});
