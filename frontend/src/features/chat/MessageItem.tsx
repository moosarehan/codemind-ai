"use client";
import { motion } from "motion/react";
import { Activity, PanelRightOpen } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { LogoMark } from "@/components/branding/Logo";
import { Badge } from "@/components/ui/primitives";
import { Tooltip } from "@/components/ui/overlays";
import { CitationList, citationTarget } from "@/features/citations/citations";
import { KIND_META, answerKind } from "@/features/self-rag/nodes";
import { withRepo } from "@/hooks/use-repo-context";
import { cn, fmtMs } from "@/lib/utils";
import type { ChatMessage } from "@/types/api";
import { Markdown } from "./Markdown";

export function MessageItem({ m, repoId, animate, selected, onInspect }: { m: ChatMessage; repoId: string; animate?: boolean; selected?: boolean; onInspect?: () => void }) {
  const router = useRouter();
  const [activeCite, setActiveCite] = useState<number | null>(null);
  const text = m.content;

  if (m.role === "system") {
    return <div role="note" className="mx-auto w-fit rounded-full border border-warning/30 bg-warning/10 px-3 py-1 text-center text-xs text-warning-text">{m.content}</div>;
  }
  if (m.role === "user") {
    return (
      <motion.div initial={animate ? { opacity: 0, y: 6 } : false} animate={{ opacity: 1, y: 0 }} className="ml-auto max-w-[85%] rounded-2xl rounded-br-md bg-violet/15 px-4 py-2.5 text-sm text-fg">
        <p className="whitespace-pre-wrap break-words">{m.content}</p>
      </motion.div>
    );
  }
  const kind = answerKind(m.reflection, m.status);
  const meta = KIND_META[kind];
  return (
    <motion.article initial={animate ? { opacity: 0, y: 8 } : false} animate={{ opacity: 1, y: 0 }} aria-label="Assistant answer"
      className={cn("group relative flex gap-3", selected && "")}>
      <div className="mt-1 hidden shrink-0 sm:block"><LogoMark size={26} title={null} /></div>
      <div className={cn("min-w-0 flex-1 rounded-2xl border bg-surface px-4 py-3 transition-colors", selected ? "border-violet/50" : "border-border",
        kind === "failed" && "border-danger/40", kind === "insufficient" && "border-warning/40")}>
        <div className="mb-2 flex flex-wrap items-center gap-1.5">
          <Tooltip content={meta.help}><span tabIndex={0} className="rounded-full"><Badge tone={meta.tone}>{meta.label}</Badge></span></Tooltip>
          {m.reflection?.usefulness_score != null && <Badge tone="neutral" icon={false}>ISUSE {m.reflection.usefulness_score}/5</Badge>}
          {m.reflection && <span className="text-[11px] text-muted">{fmtMs(m.reflection.latency_ms)} · {m.reflection.llm_calls} LLM calls</span>}
        </div>
        <Markdown text={text} citationNumbers={m.citations.map((c) => c.number)} onCitation={(n) => {
          setActiveCite(n);
          const c = m.citations.find((x) => x.number === n);
          const t = c && citationTarget(repoId, c);
          if (t?.href) router.push(t.href);
          else if (t?.external) window.open(t.external, "_blank", "noopener,noreferrer");
        }} />
        {<CitationList repoId={repoId} citations={m.citations} activeNumber={activeCite} />}
        <div className="mt-2 flex items-center gap-3 text-[11px]">
          {m.reflection && <Link href={withRepo(`/reflections/${m.id}`, repoId)} className="inline-flex items-center gap-1 text-violet-text hover:underline"><Activity className="size-3" /> Reflection report</Link>}
          {onInspect && <button onClick={onInspect} className="inline-flex items-center gap-1 text-fg-2 hover:text-fg"><PanelRightOpen className="size-3" /> Inspect evidence</button>}
        </div>
      </div>
    </motion.article>
  );
}
