"use client";
import { Check, Copy } from "lucide-react";
import { memo, useState, type ReactNode } from "react";
import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import { safeHref } from "@/lib/security/safe-url";

/**
 * Safe Markdown for model output and repository text:
 * - raw HTML is never rendered (no rehype-raw; react-markdown escapes it),
 * - the HAST tree is sanitized (rehype-sanitize, GitHub schema) BEFORE highlighting adds only hljs classes,
 * - link URLs are filtered to http(s)/mailto/in-page; images are not rendered at all.
 * Citation markers like [3] become buttons only when citation 3 exists for the message.
 */
export function linkifyCitations(md: string, numbers: Set<number>): string {
  const parts = md.split(/(```[\s\S]*?```|`[^`\n]*`)/g);
  return parts
    .map((p, i) => (i % 2 === 1 ? p : p.replace(/\[(\d{1,3})\](?!\()/g, (m, n) => (numbers.has(Number(n)) ? `[\\[${n}\\]](#cite-${n})` : m))))
    .join("");
}

const schema = {
  ...defaultSchema,
  attributes: { ...defaultSchema.attributes, code: [...(defaultSchema.attributes?.code ?? []), ["className", /^language-[\w-]+$/]] },
};

function text(node: ReactNode): string {
  if (node == null || typeof node === "boolean") return "";
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(text).join("");
  if (typeof node === "object" && "props" in node) return text((node as { props: { children?: ReactNode } }).props.children);
  return "";
}

function Pre({ children }: { children?: ReactNode }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="group relative">
      <button type="button" aria-label="Copy code" onClick={() => { void navigator.clipboard?.writeText(text(children)); setCopied(true); setTimeout(() => setCopied(false), 1400); }}
        className="absolute right-2 top-2 z-10 grid size-7 place-items-center rounded-md border border-border bg-surface text-fg-2 opacity-0 transition-opacity focus:opacity-100 group-hover:opacity-100">
        {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
      </button>
      <pre>{children}</pre>
    </div>
  );
}

export const Markdown = memo(function Markdown({ text: md, citationNumbers, onCitation }: { text: string; citationNumbers?: number[]; onCitation?: (n: number) => void }) {
  const nums = new Set(citationNumbers ?? []);
  const content = nums.size ? linkifyCitations(md, nums) : md;
  return (
    <div className="cm-markdown text-sm text-fg">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeSanitize, schema], [rehypeHighlight, { detect: true }]]}
        skipHtml
        urlTransform={(url) => (url.startsWith("#cite-") ? url : safeHref(defaultUrlTransform(url)) ?? "")}
        components={{
          pre: Pre,
          img: () => null,
          a: ({ href, children }) => {
            if (href?.startsWith("#cite-")) {
              const n = Number(href.slice(6));
              return (
                <button type="button" onClick={() => onCitation?.(n)} aria-label={`Open citation ${n}`}
                  className="mx-0.5 inline-flex h-[1.15rem] min-w-[1.15rem] -translate-y-px items-center justify-center rounded bg-violet/20 px-1 align-middle text-[10px] font-semibold text-violet-text transition-colors hover:bg-violet/35">
                  {n}
                </button>
              );
            }
            const safe = safeHref(href);
            if (!safe) return <span>{children}</span>;
            return <a href={safe} target="_blank" rel="noopener noreferrer nofollow">{children}</a>;
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
});
