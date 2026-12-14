import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { newEmail, registerViaUi } from "./helpers";

/**
 * Live public GitHub import through the UI (network access to github.com and the NVIDIA API required).
 * Uses the pinned fixture in datasets/fixtures/public_repositories.json. Records timings to data/e2e/.
 */
const FIXTURES = JSON.parse(fs.readFileSync(path.resolve(__dirname, "../../datasets/fixtures/public_repositories.json"), "utf8"));
const HTTPX = FIXTURES.repositories.find((r: { fixture: string }) => r.fixture === "httpx");

test("public GitHub import: URL → branches → index → explore files, history and issues", async ({ page }) => {
  test.setTimeout(3 * 60 * 60 * 1000);
  const t0 = Date.now();
  await registerViaUi(page, newEmail("gh"));

  await page.goto("/repositories/import");
  await page.getByRole("tab", { name: /Public GitHub/ }).click();
  await page.getByLabel("Repository URL").fill(HTTPX.url);
  await page.getByRole("button", { name: "Load branches" }).click();
  const branch = page.getByLabel("Branch");
  await expect(branch).toBeVisible({ timeout: 180_000 });
  await branch.selectOption(HTTPX.branch);
  await page.getByLabel(/History depth/).fill("150");
  await page.getByRole("checkbox", { name: /Import GitHub issues/ }).check();
  await page.getByRole("checkbox", { name: /I authorize sending/ }).check();
  await page.getByRole("button", { name: "Import and index" }).click();

  await expect(page.getByRole("list", { name: "Indexing pipeline" })).toBeVisible({ timeout: 180_000 });
  const tIndexStart = Date.now();
  const outcome = page.getByText(/^(Succeeded|Failed|Cancelled)$/).first();
  await expect(outcome).toBeVisible({ timeout: 2 * 60 * 60 * 1000 });
  expect(await outcome.innerText()).toBe("Succeeded");
  const indexSeconds = Math.round((Date.now() - tIndexStart) / 1000);

  await page.getByRole("button", { name: "Open repository" }).click();
  await expect(page).toHaveURL(/\/explorer\?repo=/);
  const repoId = new URL(page.url()).searchParams.get("repo")!;
  // Snapshot is pinned to the fixture commit when the branch tip has not moved.
  const snapLabel = await page.locator("text=/\\d+ files · [0-9a-f]{10}/").first().innerText();
  await page.getByRole("tree", { name: "Repository files" }).getByText("httpx", { exact: true }).first().click();
  await expect(page.getByRole("treeitem", { name: /_client\.py/ }).first()).toBeVisible();

  await page.goto(`/git-history?repo=${repoId}`);
  await expect(page.getByRole("list", { name: "Commits" }).getByRole("button").first()).toBeVisible({ timeout: 120_000 });
  const commits = await page.getByRole("list", { name: "Commits" }).getByRole("button").count();
  await page.getByRole("tab", { name: /Issues & PRs/ }).click();
  await expect(page.getByText(/^(#\d+|PR #\d+)/).first()).toBeVisible({ timeout: 60_000 });

  fs.mkdirSync(path.resolve(__dirname, "../../data/e2e"), { recursive: true });
  fs.writeFileSync(path.resolve(__dirname, "../../data/e2e/github-import-ui.json"), JSON.stringify({
    fixture: HTTPX, repository_id: repoId, snapshot_label: snapLabel, commits_listed: commits,
    index_seconds: indexSeconds, total_seconds: Math.round((Date.now() - t0) / 1000), finished: new Date().toISOString(),
  }, null, 2));
});
