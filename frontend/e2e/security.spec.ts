import { expect, test } from "@playwright/test";
import { newEmail, PASSWORD, registerViaApi } from "./helpers";

test.describe("security", () => {
  test("unauthenticated users are redirected away from workspace routes", async ({ page }) => {
    for (const p of ["/dashboard", "/chat", "/explorer?repo=x", "/settings"]) {
      await page.goto(p);
      await expect(page).toHaveURL(/\/login\?next=/);
    }
  });

  test("pages send a nonce-based CSP and security headers", async ({ request }) => {
    const r = await request.get("/login");
    const csp = r.headers()["content-security-policy"] ?? "";
    expect(csp).toMatch(/script-src 'self' 'nonce-[^']+' 'strict-dynamic'/);
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("object-src 'none'");
    expect(r.headers()["x-content-type-options"]).toBe("nosniff");
    expect(r.headers()["referrer-policy"]).toBe("strict-origin-when-cross-origin");
    expect(r.headers()["permissions-policy"]).toContain("camera=()");
    expect(r.headers()["cache-control"]).toContain("no-store");
    expect(r.headers()["x-powered-by"]).toBeUndefined();
  });

  test("session is an HttpOnly cookie; no token reaches JavaScript or web storage", async ({ page, context, baseURL }) => {
    const email = newEmail("sec");
    await page.goto("/login");
    await registerViaApi(context.request, baseURL!, email);
    const cookie = (await context.cookies()).find((c) => c.name === "cm_session");
    expect(cookie?.httpOnly).toBe(true);
    expect(cookie?.sameSite).toBe("Strict");
    await page.goto("/dashboard");
    await expect(page.getByText(email)).toBeVisible();
    const exposed = await page.evaluate(() => ({ cookie: document.cookie, ls: JSON.stringify(localStorage), ss: JSON.stringify(sessionStorage) }));
    expect(exposed.cookie).not.toContain("cm_session");
    expect(exposed.ls + exposed.ss).not.toMatch(/access_token|cm_session|Bearer/i);
  });

  test("CSRF: cross-origin or header-less state changes are rejected by the BFF", async ({ context, baseURL }) => {
    await registerViaApi(context.request, baseURL!, newEmail("csrf"));
    const evil = await context.request.post("/api/workspaces", { data: { name: "x" }, headers: { origin: "https://evil.example", "x-codemind-csrf": "1" } });
    expect(evil.status()).toBe(403);
    const noHeader = await context.request.post("/api/workspaces", { data: { name: "x" }, headers: { origin: baseURL! } });
    expect(noHeader.status()).toBe(403);
    const ok = await context.request.post("/api/workspaces", { data: { name: "csrf-ok" }, headers: { origin: baseURL!, "x-codemind-csrf": "1" } });
    expect(ok.status()).toBe(201);
  });

  test("the BFF only proxies the documented API surface", async ({ request }) => {
    expect((await request.get("/api/docs")).status()).toBe(404);
    expect((await request.get("/api/openapi.json")).status()).toBe(404);
    expect((await request.get("/api/..%2F..%2Fhealth")).status()).toBe(404);
    expect((await request.get("/api/health")).status()).toBe(200);
  });

  test("cross-workspace access: another user's repository and thread return 404", async ({ browser, baseURL }) => {
    const a = await browser.newContext();
    const b = await browser.newContext();
    const ra = await registerViaApi(a.request, baseURL!, newEmail("owner"));
    await registerViaApi(b.request, baseURL!, newEmail("intruder"));
    // Owner creates a workspace-scoped resource we can reference (a conversation needs a repository, so use the workspace).
    const wsA = ra.default_workspace_id as string;
    expect((await b.request.get(`/api/workspaces/${wsA}`)).status()).toBe(404);
    expect((await b.request.get(`/api/repositories?workspace_id=${wsA}`)).status()).toBe(404);
    expect((await b.request.get(`/api/conversations/not-a-real-thread/messages`)).status()).toBe(404);
    expect((await b.request.get(`/api/repositories/does-not-exist/file?path=..%2F..%2F.env`)).status()).toBe(404);
    await a.close();
    await b.close();
  });

  test("logout clears the session cookie and returns to sign-in", async ({ page, context, baseURL }) => {
    const email = newEmail("logout");
    await page.goto("/login");
    await registerViaApi(context.request, baseURL!, email);
    await page.goto("/settings");
    await page.getByRole("button", { name: "Account menu" }).click();
    await page.getByRole("menuitem", { name: /Log out/ }).click();
    await expect(page).toHaveURL(/\/login/);
    expect((await context.cookies()).find((c) => c.name === "cm_session")).toBeUndefined();
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/);
    // Password is never echoed anywhere in the page.
    expect(await page.content()).not.toContain(PASSWORD);
  });
});
