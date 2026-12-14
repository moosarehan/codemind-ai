"use client";
import dynamic from "next/dynamic";
import { useTheme } from "next-themes";
import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import type { editor } from "monaco-editor";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/primitives";
import { configureMonaco, defineThemes, monacoLanguage } from "./monaco";

configureMonaco();
const Editor = dynamic(() => import("@monaco-editor/react").then((m) => m.Editor), { ssr: false, loading: () => <Skeleton className="h-full rounded-none" /> });

/** Read-only Monaco viewer. Repository code is displayed only; it is never evaluated. */
export function CodeViewer({ content, language, highlight, path }: { content: string; language?: string | null; highlight?: { start: number; end: number } | null; path: string }) {
  const { resolvedTheme } = useTheme();
  const ed = useRef<editor.IStandaloneCodeEditor | null>(null);
  const deco = useRef<editor.IEditorDecorationsCollection | null>(null);
  const [mounted, setMounted] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const e = ed.current;
    if (!e || !mounted) return;
    deco.current?.clear();
    if (highlight && highlight.start > 0) {
      deco.current = e.createDecorationsCollection([{
        range: { startLineNumber: highlight.start, startColumn: 1, endLineNumber: highlight.end, endColumn: 1 },
        options: { isWholeLine: true, className: "cite-highlight", linesDecorationsClassName: "cite-glyph", overviewRuler: { color: "#8b5cf6", position: 4 } },
      }]);
      e.revealLinesInCenter(highlight.start, highlight.end);
      e.setPosition({ lineNumber: highlight.start, column: 1 });
    } else e.setScrollTop(0);
  }, [highlight?.start, highlight?.end, content, mounted]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="relative h-full" data-testid="code-viewer" data-highlight={highlight ? `${highlight.start}-${highlight.end}` : undefined}>
      <Button variant="secondary" size="sm" className="absolute right-4 top-2 z-10 h-7 opacity-80 hover:opacity-100" aria-label="Copy file contents"
        onClick={() => { void navigator.clipboard?.writeText(content); setCopied(true); setTimeout(() => setCopied(false), 1400); }}>
        {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />} {copied ? "Copied" : "Copy"}
      </Button>
      <Editor
        path={path}
        value={content}
        language={monacoLanguage(language)}
        theme={resolvedTheme === "light" ? "codemind-light" : "codemind-dark"}
        beforeMount={defineThemes}
        onMount={(e) => { ed.current = e; setMounted(true); }}
        options={{
          readOnly: true, domReadOnly: true, minimap: { enabled: true, scale: 1 }, fontSize: 13, fontFamily: "var(--font-geist-mono), Consolas, monospace",
          scrollBeyondLastLine: false, renderLineHighlight: "all", folding: true, smoothScrolling: true, wordWrap: "off",
          stickyScroll: { enabled: true }, links: false, contextmenu: true, automaticLayout: true, padding: { top: 8 },
          ariaLabel: `Source of ${path} (read-only)`,
        }}
      />
    </div>
  );
}
