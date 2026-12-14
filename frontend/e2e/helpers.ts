import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const PASSWORD = "Ui-e2e-password-123";
export const newEmail = (tag: string) => `${tag}-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;

export async function registerViaUi(page: Page, email: string, name = "UI E2E") {
  await page.goto("/register");
  await page.getByLabel("Display name").fill(name);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: /^Register/ }).click();
  await expect(page).toHaveURL(/\/dashboard/, { timeout: 120_000 });
}

/** Register through the BFF (same origin + CSRF header, like the browser does). */
export async function registerViaApi(request: APIRequestContext, baseURL: string, email: string) {
  const r = await request.post("/api/auth/register", {
    data: { email, password: PASSWORD, display_name: "API E2E" },
    headers: { origin: baseURL, "x-codemind-csrf": "1" },
  });
  expect(r.status()).toBe(201);
  return r.json();
}
