import { defineConfig } from "@playwright/test";

/**
 * Runs against the real local stack (Qdrant, FastAPI, worker, Next.js on :5173, live NVIDIA).
 * Uses the installed Microsoft Edge, so no browser download is required. Start the stack first
 * (scripts\start-all.ps1), then: npx playwright test
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 10 * 60 * 1000,
  expect: { timeout: 30_000 },
  workers: 1,
  fullyParallel: false,
  reporter: [["list"], ["json", { outputFile: "../data/e2e/playwright-results.json" }], ["html", { outputFolder: "../data/e2e/playwright-report", open: "never" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:5173",
    channel: "msedge",
    headless: true,
    viewport: { width: 1440, height: 900 },
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    actionTimeout: 60_000,
    navigationTimeout: 300_000,
  },
  outputDir: "../data/e2e/playwright-artifacts",
});
