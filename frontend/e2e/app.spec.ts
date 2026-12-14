import { expect, test, type Page } from "@playwright/test";
import path from "node:path";
import { newEmail, PASSWORD, registerViaUi } from "./helpers";

const ZIP = path.resolve(__dirname, "../../data/demo/taskvault.zip");
const ANSWER_TIMEOUT = 15 * 60 * 1000;

async function ask(page: Page, q: string, before: number) {
  // `before` is passed explicitly: counting right after navigation races with the message list loading.
  await expect(page.getByRole("article", { name: "Assistant answer" })).toHaveCount(before, { timeout: 120_000 });
  await page.getByLabel("Message").fill(q);
  await page.getByRole("button", { name: "Send" }).click();
  // Live workflow trace appears while the graph runs.
  await expect(page.getByRole("list", { name: "Workflow steps" }).first()).toBeVisible({ timeout: 120_000 });
  await expect(page.getByRole("article", { name: "Assistant answer" })).toHaveCount(before + 1, { timeout: ANSWER_TIMEOUT });
  return page.getByRole("article", { name: "Assistant answer" }).last();
}

test.describe.configure({ mode: "serial" });

test("full flow: register → ZIP import → live indexing → chat (no-retrieval + cited) → citation → reflection → graph → history → resume", async ({ page }) => {
  test.setTimeout(3 * 60 * 60 * 1000);
  const email = newEmail("ui");

  await test.step("register", async () => {
    await registerViaUi(page, email);
    await expect(page.getByRole("heading", { name: "Repository intelligence" })).toBeVisible();
  });

  await test.step("import ZIP and watch real indexing events", async () => {
    await page.goto("/repositories/import");
    await page.getByLabel("Display name (optional)").fill("taskvault-ui");
    await page.getByLabel("ZIP file").setInputFiles(ZIP);
    await page.getByRole("checkbox", { name: /I authorize sending/ }).check();
    await page.getByRole("button", { name: "Import and index" }).click();
    await expect(page.getByText("Live (Server-Sent Events)")).toBeVisible({ timeout: 120_000 });
    await expect(page.getByRole("list", { name: "Indexing pipeline" })).toBeVisible();
    await expect(page.getByText("Succeeded", { exact: true }).first()).toBeVisible({ timeout: 2 * 60 * 60 * 1000 });
    await page.getByRole("button", { name: "Go to chat" }).click();
    await expect(page).toHaveURL(/\/chat\?repo=/);
  });

  await test.step("general question skips retrieval", async () => {
    const a = await ask(page, "What is dependency injection?", 0);
    await expect(a.getByText("General knowledge")).toBeVisible();
  });

  let chatUrl = "";
  await test.step("repository question streams a labelled draft, then a grounded answer with citations", async () => {
    await page.getByLabel("Message").fill("Where is authentication implemented in this repository?");
    await page.getByRole("button", { name: "Send" }).click();
    // Tokens stream live from the model into a draft that is explicitly marked unverified.
    const draft = page.getByRole("region", { name: "Draft answer, not yet verified" });
    await expect(draft).toBeVisible({ timeout: 10 * 60 * 1000 });
    await expect(draft).not.toBeEmpty();
    await expect(page.getByRole("article", { name: "Assistant answer" })).toHaveCount(2, { timeout: ANSWER_TIMEOUT });
    await expect(draft).toHaveCount(0);
    const a = page.getByRole("article", { name: "Assistant answer" }).last();
    chatUrl = page.url();
    await expect(a.getByRole("list", { name: "Sources" })).toBeVisible();
    await a.getByRole("list", { name: "Sources" }).getByRole("link").first().click();
    await expect(page).toHaveURL(/\/explorer\?.*path=.*start=\d+/);
    await expect(page.getByTestId("code-viewer")).toHaveAttribute("data-highlight", /\d+-\d+/);
    await expect(page.locator(".cite-highlight").first()).toBeVisible({ timeout: 120_000 });
    await page.goto(chatUrl);
  });

  await test.step("follow-up and reflection dashboard", async () => {
    await ask(page, "Which tests cover it?", 2);
    await page.getByRole("link", { name: "Reflection report" }).last().click();
    await expect(page.getByText("Executed LangGraph workflow")).toBeVisible();
    await expect(page.locator(".react-flow__node").first()).toBeVisible();
    await page.getByRole("radio", { name: "Timeline" }).click();
    await expect(page.getByRole("list", { name: "Execution timeline" })).toBeVisible();
    await page.goto(chatUrl);
  });

  await test.step("dependency graph", async () => {
    await page.getByRole("link", { name: "Dependencies" }).first().click();
    await expect(page.locator(".react-flow__node").first()).toBeVisible({ timeout: 120_000 });
    await page.getByLabel("Search symbols").fill("login_user");
    await page.getByRole("button", { name: /login_user/ }).first().click();
    await expect(page.getByText(/Potential impact of a change/)).toBeVisible();
  });

  await test.step("git history with Monaco diff", async () => {
    await page.getByRole("link", { name: "Git History" }).first().click();
    await page.getByRole("list", { name: "Commits" }).getByRole("button").first().click();
    await expect(page.getByRole("button", { name: /Ask AI about this commit/ })).toBeVisible();
    await expect(page.getByTestId("diff-viewer").first()).toBeVisible({ timeout: 120_000 });
  });

  await test.step("log out, log back in, resume the conversation", async () => {
    await page.getByRole("button", { name: "Account menu" }).click();
    await page.getByRole("menuitem", { name: /Log out/ }).click();
    await expect(page).toHaveURL(/\/login/);
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: /^Sign in/ }).click();
    await expect(page).toHaveURL(/\/dashboard/);
    await page.goto(chatUrl);
    await expect(page.getByText("Which tests cover it?").first()).toBeVisible();
    await expect(page.getByRole("article", { name: "Assistant answer" })).toHaveCount(3);
  });
});
