import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { newEmail, registerViaApi } from "./helpers";

/**
 * Screenshots of major pages at desktop and mobile widths (saved to data/e2e/screenshots for review), axe-core
 * WCAG 2.x A/AA scans, horizontal-overflow checks, and a WebGL-unavailable fallback check.
 * Set E2E_REPO_EMAIL/E2E_REPO_PASSWORD to an account that already has an indexed repository to capture repo pages.
 */
const SHOTS = "../data/e2e/screenshots";
const VIEWPORTS = [{ name: "desktop", width: 1440, height: 900 }, { name: "laptop", width: 1024, height: 768 }, { name: "tablet", width: 768, height: 1024 }, { name: "mobile", width: 390, height: 844 }];

async function noHorizontalOverflow(page: import("@playwright/test").Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "page should not scroll horizontally").toBeLessThanOrEqual(1);
}

for (const vp of VIEWPORTS) {
  test(`public pages @${vp.name}`, async ({ page }) => {
    await page.setViewportSize(vp);
    for (const [name, url] of [["landing", "/"], ["login", "/login"], ["register", "/register"]]) {
      await page.goto(url);
      await page.waitForTimeout(2500); // let entrance animations and the 3D scene settle
      if (name === "landing") {
        // Sections reveal on scroll; scroll through once so the full-page capture shows them.
        for (let y = 0; y < 8000; y += 600) { await page.mouse.wheel(0, 600); await page.waitForTimeout(150); }
        await page.evaluate(() => window.scrollTo(0, 0));
        await page.waitForTimeout(800);
      }
      await noHorizontalOverflow(page);
      await page.screenshot({ path: `${SHOTS}/${vp.name}-${name}.png`, fullPage: name === "landing" });
    }
  });
}

test("accessibility: public pages have no serious axe violations", async ({ page }) => {
  for (const url of ["/", "/login", "/register"]) {
    await page.goto(url);
    await page.waitForTimeout(1500);
    const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).exclude("canvas").analyze();
    const serious = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(serious.map((v) => `${url}: ${v.id} (${v.nodes.length})`)).toEqual([]);
  }
});

test("workspace pages: screenshots, overflow and axe", async ({ page, context, baseURL }) => {
  test.setTimeout(10 * 60 * 1000);
  if (process.env.E2E_REPO_EMAIL && process.env.E2E_REPO_PASSWORD) {
    const r = await context.request.post("/api/auth/login", { data: { email: process.env.E2E_REPO_EMAIL, password: process.env.E2E_REPO_PASSWORD }, headers: { origin: baseURL!, "x-codemind-csrf": "1" } });
    expect(r.ok()).toBeTruthy();
  } else {
    await page.goto("/login");
    await registerViaApi(context.request, baseURL!, newEmail("visual"));
  }
  const pages = ["/dashboard", "/repositories", "/repositories/import", "/chat", "/explorer", "/dependencies", "/git-history", "/reflections", "/settings"];
  const violations: string[] = [];
  for (const vp of [VIEWPORTS[0], VIEWPORTS[3]]) {
    await page.setViewportSize(vp);
    for (const p of pages) {
      await page.goto(p);
      await page.waitForLoadState("networkidle").catch(() => {});
      await page.waitForTimeout(1500);
      await noHorizontalOverflow(page);
      await page.screenshot({ path: `${SHOTS}/${vp.name}${p.replace(/\//g, "-")}.png` });
      if (vp.name === "desktop") {
        const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).exclude("canvas").exclude(".monaco-editor").exclude(".react-flow").analyze();
        violations.push(...res.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${p}: ${v.id} (${v.nodes.length})`));
      }
    }
  }
  expect(violations).toEqual([]);
});

test("WebGL unavailable: login still works and shows the static fallback", async ({ browser }) => {
  const ctx = await browser.newContext();
  await ctx.addInitScript(() => {
    const proto = HTMLCanvasElement.prototype as any;
    const orig = proto.getContext;
    proto.getContext = function (this: HTMLCanvasElement, type: string, ...rest: unknown[]) {
      if (String(type).startsWith("webgl")) return null;
      return orig.call(this, type, ...rest);
    };
  });
  const page = await ctx.newPage();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/login");
  await expect(page.locator('[data-testid="scene-fallback"][data-reason="no-webgl"]').first()).toBeVisible();
  await expect(page.getByLabel("Email")).toBeEditable();
  await ctx.close();
});

test("reduced motion: 3D scene is replaced by the static rendering", async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: "reduce", viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await page.goto("/login");
  await expect(page.locator('[data-testid="scene-fallback"][data-reason="reduced-motion"]').first()).toBeVisible();
  expect(await page.locator("canvas").count()).toBe(0);
  await ctx.close();
});

test("3D scene renders a WebGL canvas when supported", async ({ page }) => {
  await page.goto("/login");
  const scene = page.getByTestId("three-scene").first();
  await expect(scene).toBeVisible({ timeout: 120_000 });
  await expect(scene.locator("canvas")).toHaveCount(1);
  await expect(scene).toHaveAttribute("aria-hidden", "true");
});
