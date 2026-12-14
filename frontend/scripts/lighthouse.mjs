// Lighthouse measurement of the production build (npm run build && npm run start) using the installed Edge.
// Public pages are measured logged out; workspace pages with a session cookie for a dedicated account created
// through the BFF. Results: ../data/e2e/lighthouse/<page>-<form>.json and summary.json.
import { execFileSync, spawn } from "node:child_process";
import os from "node:os";
import fs from "node:fs";
import path from "node:path";

const BASE = process.env.LH_BASE ?? "http://localhost:5173";
const EDGE = process.env.CHROME_PATH ?? "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const OUT = path.resolve("../data/e2e/lighthouse");
fs.mkdirSync(OUT, { recursive: true });

async function sessionCookie() {
  const r = await fetch(`${BASE}/api/auth/register`, {
    method: "POST",
    headers: { "content-type": "application/json", origin: BASE, "x-codemind-csrf": "1" },
    body: JSON.stringify({ email: `lh-${Date.now()}@example.com`, password: "Lighthouse-pass-123", display_name: "Lighthouse" }),
  });
  if (!r.ok) throw new Error(`register failed ${r.status}`);
  const m = /cm_session=([^;]+)/.exec(r.headers.get("set-cookie") ?? "");
  if (!m) throw new Error("no session cookie");
  return `cm_session=${m[1]}`;
}

const cookie = await sessionCookie();
// Launch Edge ourselves on a debugging port and let Lighthouse attach (avoids NO_NAVSTART with Lighthouse-launched
// headless Edge on Windows). A throwaway profile keeps it isolated from the user's browser.
const PORT = 9333;
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "cm-lh-"));
const edge = spawn(EDGE, [`--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`, ...(process.env.LH_HEADLESS === "1" ? ["--headless=old"] : []), "--no-first-run", "--window-size=1350,940",
  "--no-default-browser-check", "--disable-extensions", "about:blank"], { stdio: "ignore" });
for (let i = 0; i < 60; i++) {
  try { if ((await fetch(`http://127.0.0.1:${PORT}/json/version`)).ok) break; } catch { /* starting */ }
  await new Promise((r) => setTimeout(r, 500));
}
const ALL_RUNS = [
  { name: "landing", url: "/", auth: false },
  { name: "login", url: "/login", auth: false },
  { name: "dashboard", url: "/dashboard", auth: true },
  { name: "chat", url: "/chat", auth: true },
  { name: "explorer", url: "/explorer", auth: true },
];
const only = process.env.LH_ONLY ? process.env.LH_ONLY.split(",") : null;
const runs = only ? ALL_RUNS.filter((r) => only.includes(r.name)) : ALL_RUNS;
const forms = process.env.LH_FORMS ? process.env.LH_FORMS.split(",") : ["desktop", "mobile"];
const summary = [];
for (const form of forms) {
  for (const r of runs) {
    const file = path.join(OUT, `${r.name}-${form}.json`);
    const args = [path.resolve("node_modules/lighthouse/cli/index.js"), `${BASE}${r.url}`, "--output=json", `--output-path=${file}`,
      "--only-categories=performance,accessibility,best-practices", "--quiet", `--port=${PORT}`,
      ...(form === "desktop" ? ["--preset=desktop"] : []),
      ...(r.auth ? [`--extra-headers=${JSON.stringify({ Cookie: cookie })}`] : [])];
    try {
      // NO_NAVSTART trace errors are intermittent with headless Edge; Lighthouse's guidance is to run again.
      let attempt = 0;
      for (;;) {
        try {
          execFileSync(process.execPath, args, { env: { ...process.env, CHROME_PATH: EDGE }, stdio: "inherit", timeout: 600_000 });
          break;
        } catch (err) {
          if (++attempt >= 4) throw err;
        }
      }
      const j = JSON.parse(fs.readFileSync(file, "utf8"));
      const a = j.audits;
      const row = {
        page: r.name, form, url: j.finalDisplayedUrl,
        performance: Math.round(j.categories.performance.score * 100),
        accessibility: Math.round(j.categories.accessibility.score * 100),
        best_practices: Math.round(j.categories["best-practices"].score * 100),
        FCP_ms: Math.round(a["first-contentful-paint"].numericValue), LCP_ms: Math.round(a["largest-contentful-paint"].numericValue),
        TBT_ms: Math.round(a["total-blocking-time"].numericValue), CLS: Number(a["cumulative-layout-shift"].numericValue.toFixed(3)),
        SI_ms: Math.round(a["speed-index"].numericValue),
      };
      summary.push(row);
      console.log(JSON.stringify(row));
    } catch (e) {
      summary.push({ page: r.name, form, error: String(e).slice(0, 200) });
      console.log(`FAILED ${r.name} ${form}`);
    }
  }
}
edge.kill();
fs.writeFileSync(path.join(OUT, "summary.json"), JSON.stringify({ base: BASE, browser: "Microsoft Edge (headless)", when: new Date().toISOString(), results: summary }, null, 2));
