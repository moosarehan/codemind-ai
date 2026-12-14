"use client";
import dynamic from "next/dynamic";
import { useTheme } from "next-themes";
import { useMemo } from "react";
import { Skeleton } from "@/components/ui/primitives";
import { configureMonaco, defineThemes, diffToSides, monacoLanguage } from "@/features/explorer/monaco";

configureMonaco();
const DiffEditor = dynamic(() => import("@monaco-editor/react").then((m) => m.DiffEditor), { ssr: false, loading: () => <Skeleton className="h-full" /> });

const EXT: Record<string, string> = { py: "python", ts: "typescript", tsx: "typescript", js: "javascript", jsx: "javascript", md: "markdown", json: "json", yml: "yaml", yaml: "yaml", sql: "sql", html: "html", css: "css", java: "java", cs: "csharp", go: "go", toml: "toml" };

/** Monaco diff of the hunks recorded for one file (the backend stores unified diffs, not full file versions). */
export function DiffViewer({ diff, path, inline }: { diff: string; path: string; inline: boolean }) {
  const { resolvedTheme } = useTheme();
  const sides = useMemo(() => diffToSides(diff), [diff]);
  const lines = Math.max(sides.original.split("\n").length, sides.modified.split("\n").length);
  return (
    <div style={{ height: Math.min(560, Math.max(140, lines * 19 + 24)) }} className="overflow-hidden rounded-lg border border-border" data-testid="diff-viewer">
      <DiffEditor original={sides.original} modified={sides.modified} language={monacoLanguage(EXT[path.split(".").pop() ?? ""] ?? null)}
        theme={resolvedTheme === "light" ? "codemind-light" : "codemind-dark"} beforeMount={defineThemes}
        options={{ readOnly: true, originalEditable: false, renderSideBySide: !inline, minimap: { enabled: false }, scrollBeyondLastLine: false, fontSize: 12, automaticLayout: true, renderOverviewRuler: false, ariaLabel: `Diff of ${path}` }} />
    </div>
  );
}
