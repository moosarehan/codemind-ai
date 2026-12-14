"use client";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { Activity, Check, CircleSlash, Loader2, X } from "lucide-react";
import Link from "next/link";
import { Badge, Skeleton, statusTone } from "@/components/ui/primitives";
import { citationTarget } from "@/features/citations/citations";
import { KIND_META, answerKind, nodeLabel, nodeLive } from "@/features/self-rag/nodes";
import { withRepo } from "@/hooks/use-repo-context";
import { endpoints, qk } from "@/lib/api/endpoints";
import { cn, fmtMs, shortSha, titleCase } from "@/lib/utils";
import type { ChatMessage } from "@/types/api";
import type { LiveNode } from "./use-chat-stream";

/** Live workflow trace while a question runs (real node_start/node_end events). */
export function LiveTrace({ nodes, compact }: { nodes: LiveNode[]; compact?: boolean }) {
  const current = [...nodes].reverse().find((n) => n.running);
  const grades = nodes.flatMap((n) => (n.node === "relevance_grader" ? ((n.event?.data?.grades as any[]) ?? []) : []));
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 text-sm" aria-live="polite">
        <Loader2 className="size-4 animate-spin text-violet-text" aria-hidden />
        <span className="text-fg">{current ? nodeLive(current.node) : "Waiting for the workflow…"}</span>
      </div>
      <ol className="space-y-1" aria-label="Workflow steps">
        <AnimatePresence initial={false}>
          {nodes.map((n) => (
            <motion.li key={n.key} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} className="flex items-start gap-2 text-xs">
              <span className="mt-0.5 grid size-4 shrink-0 place-items-center">
                {n.running ? <Loader2 className="size-3.5 animate-spin text-violet-text" /> : n.event?.status === "error" ? <X className="size-3.5 text-danger-text" /> : <Check className="size-3.5 text-success-text" />}
              </span>
              <span className="min-w-0">
                <span className="font-medium text-fg">{nodeLabel(n.node)}</span>
                {!compact && n.event?.summary && <span className="block text-fg-2">{n.event.summary}</span>}
              </span>
              {n.event && <span className="ml-auto shrink-0 font-mono text-[10px] text-muted">{fmtMs(n.event.duration_ms)}</span>}
            </motion.li>
          ))}
        </AnimatePresence>
      </ol>
      {!compact && grades.length > 0 && (
        <div>
          <h4 className="mb-1 text-2xs uppercase tracking-wider text-muted">Evidence graded so far (ISREL)</h4>
          <ul className="space-y-1">
            {grades.map((g: any) => (
              <li key={g.evidence_id} className="flex items-center gap-2 text-xs">
                <Badge tone={statusTone(g.label)}>{g.evidence_id}</Badge>
                <span className="truncate text-fg-2">{g.explanation}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-[11px] text-muted">The answer is shown only after grounding and usefulness checks complete.</p>
    </div>
  );
}

/** Evidence + Self-RAG inspection for one assistant message, from its persisted reflection report. */
export function EvidencePanel({ repoId, message }: { repoId: string; message: ChatMessage | null }) {
  const rep = useQuery({ queryKey: qk.reflection(message?.id ?? ""), queryFn: () => endpoints.reflection(message!.id), enabled: !!message?.reflection });
  if (!message) return <p className="p-4 text-xs text-muted">Select an answer to inspect its evidence and reflection results.</p>;
  const kind = answerKind(message.reflection, message.status);
  const r = rep.data;
  const relevant = new Set((r?.relevance_grades ?? []).filter((g) => g.label !== "IRRELEVANT").map((g) => g.evidence_id));

  return (
    <div className="space-y-5 p-4 text-xs">
      <section>
        <Badge tone={KIND_META[kind].tone}>{KIND_META[kind].label}</Badge>
        <p className="mt-1.5 text-fg-2">{KIND_META[kind].help}</p>
        {message.reflection && (
          <Link href={withRepo(`/reflections/${message.id}`, repoId)} className="mt-2 inline-flex items-center gap-1 text-violet-text hover:underline"><Activity className="size-3.5" /> Full reflection report</Link>
        )}
      </section>

      {message.reflection && (
        <section className="grid grid-cols-2 gap-2">
          {[
            ["Retrieval", message.reflection.retrieval_required ? "required" : "skipped"],
            ["Grounding", message.reflection.grounding_label ? titleCase(message.reflection.grounding_label) : "n/a"],
            ["Usefulness", message.reflection.usefulness_score != null ? `${message.reflection.usefulness_score}/5` : "n/a"],
            ["Sufficiency", message.reflection.sufficiency_status ? titleCase(message.reflection.sufficiency_status) : "n/a"],
            ["Retries", `${message.reflection.retrieval_attempts} retrieval · ${Math.max(0, message.reflection.generation_attempts - 1)} gen`],
            ["Cost", `${message.reflection.llm_calls} LLM calls · ${fmtMs(message.reflection.latency_ms)}`],
          ].map(([k, v]) => (
            <div key={k} className="rounded-lg border border-border bg-bg-2 p-2"><div className="text-[10px] uppercase tracking-wider text-muted">{k}</div><div className="mt-0.5 text-fg">{v}</div></div>
          ))}
        </section>
      )}

      {rep.isLoading && <Skeleton className="h-24" />}
      {r && r.retrieval_sources.length > 0 && (
        <section>
          <h4 className="mb-1 font-semibold text-fg">Retrieval sources</h4>
          <div className="flex flex-wrap gap-1">{r.retrieval_sources.map((s) => <Badge key={s} tone="violet" icon={false}>{titleCase(s)}</Badge>)}</div>
          <p className="mt-1 text-muted">{r.retrieval_query_count} queries · {r.qdrant_queries} Qdrant searches · {r.retrieved_count} retrieved</p>
        </section>
      )}

      {message.citations.length > 0 && (
        <section>
          <h4 className="mb-1.5 font-semibold text-fg">Cited evidence ({message.citations.length})</h4>
          <ul className="space-y-2">
            {message.citations.map((c) => {
              const t = citationTarget(repoId, c);
              return (
                <li key={c.number} className="rounded-lg border border-border bg-bg-2 p-2">
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono text-[10px] font-semibold text-violet-text">[{c.number}]</span>
                    {t.href ? <Link href={t.href} className="min-w-0 truncate text-fg hover:underline">{c.label}</Link> : <span className="min-w-0 truncate text-fg">{c.label}</span>}
                  </div>
                  <div className="mt-0.5 font-mono text-[10px] text-muted">
                    {titleCase(c.source_type)}{c.start_line ? ` · L${c.start_line}–${c.end_line ?? c.start_line}` : ""}{c.page_number ? ` · p.${c.page_number}` : ""}{c.commit_sha ? ` · ${shortSha(c.commit_sha, 8)}` : ""}
                  </div>
                  {c.snippet && <pre className="mt-1.5 max-h-28 overflow-auto rounded bg-bg p-1.5 font-mono text-[10px] leading-snug text-fg-2">{c.snippet}</pre>}
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {r && r.relevance_grades.length > 0 && (
        <section>
          <h4 className="mb-1.5 font-semibold text-fg">Relevance grading (ISREL)</h4>
          <p className="mb-1.5 text-muted">{r.relevant_count} kept · {r.rejected_count} rejected</p>
          <ul className="space-y-1">
            {r.relevance_grades.map((g) => (
              <li key={g.evidence_id} className={cn("flex items-start gap-2", !relevant.has(g.evidence_id) && "text-fg-2")}>
                {g.label === "IRRELEVANT" ? <CircleSlash className="mt-0.5 size-3 shrink-0 text-danger-text" aria-hidden /> : <Check className="mt-0.5 size-3 shrink-0 text-success-text" aria-hidden />}
                <span><span className="font-mono text-fg">{g.evidence_id}</span> <span className="text-muted">{titleCase(g.label)}</span> — <span className="text-fg-2">{g.explanation}</span></span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {r && r.claims.length > 0 && (
        <section>
          <h4 className="mb-1.5 font-semibold text-fg">Grounding (ISSUP claims)</h4>
          <ul className="space-y-1.5">
            {r.claims.map((c) => (
              <li key={c.claim_id} className="rounded-lg border border-border p-2">
                <Badge tone={statusTone(c.status)}>{titleCase(c.status)}</Badge>
                <p className="mt-1 text-fg">{c.text}</p>
                {c.explanation && <p className="mt-0.5 text-muted">{c.explanation}</p>}
              </li>
            ))}
          </ul>
        </section>
      )}

      {r?.usefulness && Object.keys(r.usefulness).length > 0 && (
        <section>
          <h4 className="mb-1 font-semibold text-fg">Usefulness (ISUSE)</h4>
          {r.usefulness.feedback && <p className="text-fg-2">{String(r.usefulness.feedback)}</p>}
          {[...((r.usefulness.missing_information as string[]) ?? []), ...((r.usefulness.weaknesses as string[]) ?? [])].length > 0 && (
            <ul className="mt-1 list-disc pl-4 text-muted">{[...((r.usefulness.missing_information as string[]) ?? []), ...((r.usefulness.weaknesses as string[]) ?? [])].map((m) => <li key={m}>{m}</li>)}</ul>
          )}
          <p className="mt-1 text-[10px] text-muted">LLM judgment, not independently measured accuracy.</p>
        </section>
      )}
      {r?.limitations?.length ? (
        <section><h4 className="mb-1 font-semibold text-fg">Limitations</h4><ul className="list-disc space-y-0.5 pl-4 text-fg-2">{r.limitations.map((l) => <li key={l}>{l}</li>)}</ul></section>
      ) : null}
    </div>
  );
}
