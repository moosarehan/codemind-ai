// Copies the self-hosted Monaco build into public/monaco so the editor never loads from a CDN
// (keeps the Content-Security-Policy to 'self'). Runs before `dev` and `build`.
import { cpSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";



const pkgDir = join(process.cwd(), "node_modules", "monaco-editor");
const version = JSON.parse(readFileSync(join(pkgDir, "package.json"), "utf8")).version;
const src = join(pkgDir, "min", "vs");
const dest = join(process.cwd(), "public", "monaco", "vs");
const stamp = join(process.cwd(), "public", "monaco", ".version");

if (!existsSync(src)) {
  console.error(`monaco-editor ${version} has no min/vs build at ${src}`);
  process.exit(1);
}
if (existsSync(stamp) && readFileSync(stamp, "utf8") === version) process.exit(0);
mkdirSync(dest, { recursive: true });
cpSync(src, dest, { recursive: true });
writeFileSync(stamp, version);
console.log(`Copied monaco-editor ${version} to public/monaco/vs`);
