"use client";
import { loader, type Monaco } from "@monaco-editor/react";

/**
 * Monaco is served from /monaco/vs (copied from node_modules by scripts/copy-monaco.mjs), never from a CDN, so the
 * Content-Security-Policy can stay 'self'. Editor workers run from same-origin URLs.
 */
let configured = false;
export function configureMonaco() {
  if (configured || typeof window === "undefined") return;
  configured = true;
  loader.config({ paths: { vs: "/monaco/vs" } });
}

export function defineThemes(monaco: Monaco) {
  monaco.editor.defineTheme("codemind-dark", {
    base: "vs-dark",
    inherit: true,
    rules: [
      { token: "comment", foreground: "7c879b", fontStyle: "italic" },
      { token: "keyword", foreground: "c4b5fd" },
      { token: "string", foreground: "67e8f9" },
      { token: "number", foreground: "fbbf24" },
      { token: "type", foreground: "f0abfc" },
    ],
    colors: {
      "editor.background": "#0a0e17",
      "editor.lineHighlightBackground": "#121827",
      "editorLineNumber.foreground": "#4b5568",
      "editorLineNumber.activeForeground": "#a0aec0",
      "editor.selectionBackground": "#8b5cf640",
      "editorIndentGuide.background1": "#1c2436",
      "editorGutter.background": "#0a0e17",
      "diffEditor.insertedTextBackground": "#22c55e22",
      "diffEditor.removedTextBackground": "#f43f5e22",
    },
  });
  monaco.editor.defineTheme("codemind-light", {
    base: "vs",
    inherit: true,
    rules: [{ token: "keyword", foreground: "6d28d9" }, { token: "string", foreground: "0e7490" }],
    colors: { "editor.background": "#ffffff", "editor.selectionBackground": "#7c3aed30" },
  });
}

const LANG: Record<string, string> = {
  python: "python", javascript: "javascript", typescript: "typescript", tsx: "typescript", jsx: "javascript", java: "java",
  c: "c", cpp: "cpp", csharp: "csharp", c_sharp: "csharp", kotlin: "kotlin", sql: "sql", html: "html", css: "css", json: "json",
  yaml: "yaml", toml: "ini", xml: "xml", markdown: "markdown", dockerfile: "dockerfile", shell: "shell", bash: "shell", go: "go", rust: "rust", ruby: "ruby", php: "php",
};
export const monacoLanguage = (lang?: string | null) => (lang ? LANG[lang.toLowerCase()] ?? "plaintext" : "plaintext");

/** Rebuild before/after text for the Monaco diff editor from a unified diff (only the hunks are available). */
export function diffToSides(diff: string) {
  const original: string[] = [];
  const modified: string[] = [];
  for (const line of diff.split("\n")) {
    if (line.startsWith("+++") || line.startsWith("---") || line.startsWith("diff ") || line.startsWith("index ")) continue;
    if (line.startsWith("@@")) {
      original.push(`⋯ ${line}`);
      modified.push(`⋯ ${line}`);
    } else if (line.startsWith("+")) modified.push(line.slice(1));
    else if (line.startsWith("-")) original.push(line.slice(1));
    else if (line.startsWith("\\")) continue;
    else {
      original.push(line.slice(1));
      modified.push(line.slice(1));
    }
  }
  return { original: original.join("\n"), modified: modified.join("\n") };
}
