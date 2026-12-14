"use client";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Clock, Cpu, FileSearch, GitBranch, Repeat, ShieldCheck, Sparkles, Target } from "lucide-react";
import Link from "next/link";
import { use, useState } from "react";
import { Card, CardHeader, ErrorNote, Notice, PageHeader, Skeleton, Stat, Badge, statusTone } from "@/components/ui/primitives";
import { Segmented } from "@/components/ui/overlays";
import { WorkflowGraph } from "@/features/self-rag/WorkflowGraph";
import { KIND_META, answerKind, nodeLabel } from "@/features/self-rag/nodes";
import { useRepoContext, withRepo } from "@/hooks/use-repo-context";
import { endpoints, qk } from "@/lib/api/endpoints";
import { fmtMs, fmtNum, titleCase } from "@/lib/utils";

export default function ReflectionReportPage({ params }: { params: Promise<{ messageId: string }> }) {
  const { messageId } = use(params);
  const { repoId } = useRepoContext();
  const rep = useQuery({ queryKey: qk.reflection(messageId), queryFn: () => endpoints.reflection(messageId) });
  const structure = useQuery({ queryKey: qk.graph, queryFn: endpoints.graph, staleTime: Infinity });
  const [view, setView] = useState("graph");
  const [sel, setSel] = useState<string | null>(null);

  if (rep.isLoading) return <div className="space-y-4 p-6"><Skeleton className="h-10 w-1/2" /><Skeleton className="h-28" /><Skeleton className="h-96" /></div>;
  if (rep.error) return <div className="p-6"><ErrorNote>{(rep.error as Error).message}</ErrorNote></div>;
  const r = rep.data!;
  const kind = answerKind({ retrieval_required: r.retrieval_required, grounding_label: r.grounding_label, final_status: r.final_status });
  const selEvents = r.events.filter((e) => e.node === sel);
  const byNode = Object.entries(r.model_usage.by_node ?? {});

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-4 md:p-6">
      <Link href={withRepo("/chat", repoId)} className="inline-flex items-center gap-1 text-xs text-fg-2 hover:text-fg"><ArrowLeft className="size-3.5" /> Back to chat</Link>
      <PageHeader eyebrow="Self-RAG reflection report" title={r.question}
        description={r.standalone_question !== r.question ? <>Contextualized as: <span className="text-fg">{r.standalone_question}</span></> : undefined}
        actions={<Badge tone={KIND_META[kind].tone}>{KIND_META[kind].label}</Badge>} />
      <Notice>{r.note || "Recorded results from the actual LangGraph run. Decision summaries are concise explanations, not model chain-of-thought. Scores are LLM judgments, not calibrated probabilities."}</Notice>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <Stat icon={<Target className="size-3" />} label="RETRIEVE" value={r.retrieval_required ? "Required" : "Skipped"} hint={r.retrieval_decision ?? undefined} />
        <Stat icon={<FileSearch className="size-3" />} label="Retrieved / relevant / rejected" value={`${r.retrieved_count} / ${r.relevant_count} / ${r.rejected_count}`} hint={`${r.retrieval_query_count} queries · ${r.qdrant_queries} Qdrant`} />
        <Stat icon={<ShieldCheck className="size-3" />} label="Sufficiency" value={r.sufficiency_status ? titleCase(r.sufficiency_status) : "n/a"} />
        <Stat icon={<ShieldCheck className="size-3" />} label="Grounding (ISSUP)" value={r.grounding_label ? titleCase(r.grounding_label) : "n/a"} />
        <Stat icon={<Sparkles className="size-3" />} label={`Usefulness (≥${r.usefulness_threshold})`} value={r.usefulness_score != null ? `${r.usefulness_score}/5` : "n/a"} />
        <Stat icon={<Repeat className="size-3" />} label="Retries" value={`${r.retrieval_attempts}/${r.max_retries?.retrieval ?? "?"} · ${Math.max(0, r.generation_attempts - 1)}/${r.max_retries?.generation ?? "?"}`} hint="retrieval · generation" />
        <Stat icon={<Cpu className="size-3" />} label="LLM calls" value={fmtNum(r.model_usage.llm_calls)} hint={`${fmtNum(r.model_usage.embedding_calls)} embedding calls`} />
        <Stat icon={<Cpu className="size-3" />} label="Tokens" value={fmtNum(r.model_usage.prompt_tokens + r.model_usage.completion_tokens)} hint={`${fmtNum(r.model_usage.prompt_tokens)} in · ${fmtNum(r.model_usage.completion_tokens)} out`} />
        <Stat icon={<Clock className="size-3" />} label="Latency" value={fmtMs(r.latency_ms)} />
        <Stat icon={<GitBranch className="size-3" />} label="Final status" value={titleCase(r.final_status)} />
        <Stat label="Model" value={<span className="text-xs">{String(r.models?.llm ?? "—")}</span>} />
        <Stat label="Decision confidence" value={r.decision_confidence != null ? r.decision_confidence.toFixed(2) : "—"} hint="model-reported, uncalibrated" />
      </div>

      <Card>
        <CardHeader title="Executed LangGraph workflow" description="Highlighted nodes and animated edges are the route this question actually took. ×N marks retry loops. Select a node for details."
          action={<Segmented label="Workflow view" value={view} onValueChange={setView} options={[{ value: "graph", label: "Graph" }, { value: "timeline", label: "Timeline" }]} />} />
        <div className="grid gap-4 p-4 lg:grid-cols-[1fr_300px]">
          <div>
            {view === "graph" ? (structure.data ? <WorkflowGraph structure={structure.data} route={r.route} events={r.events} selected={sel} onSelect={setSel} /> : <Skeleton className="h-[520px]" />) : (
              <ol className="relative space-y-2 border-l border-border pl-5" aria-label="Execution timeline">
                {r.events.map((e, i) => (
                  <li key={i} className="relative">
                    <span className={`absolute -left-[25px] top-1.5 size-2.5 rounded-full ${e.status === "error" ? "bg-danger" : "bg-violet"}`} aria-hidden />
                    <button onClick={() => setSel(e.node)} className="w-full rounded-lg border border-border bg-surface p-2.5 text-left hover:border-violet/40">
                      <div className="flex items-center gap-2 text-xs"><span className="font-medium text-fg">{i + 1}. {nodeLabel(e.node)}</span><Badge tone={e.status === "error" ? "danger" : "success"}>{e.status}</Badge><span className="ml-auto font-mono text-muted">{fmtMs(e.duration_ms)}</span></div>
                      <p className="mt-1 text-xs text-fg-2">{e.summary}</p>
                    </button>
                  </li>
                ))}
              </ol>
            )}
          </div>
          <aside className="rounded-xl border border-border bg-bg-2 p-3 text-xs" aria-live="polite">
            {!sel ? <p className="text-muted">Select a node to see what it decided.</p> : (
              <>
                <h3 className="text-sm font-semibold">{nodeLabel(sel)}</h3>
                {!selEvents.length && <p className="mt-1 text-muted">Not executed for this question.</p>}
                {selEvents.map((e, i) => (
                  <div key={i} className="mt-2 rounded-lg border border-border p-2">
                    <div className="flex justify-between"><span className="text-muted">Visit {i + 1}</span><span className="font-mono text-muted">{fmtMs(e.duration_ms)}</span></div>
                    <p className="mt-1 text-fg">{e.summary}</p>
                    {Object.keys(e.data ?? {}).length > 0 && (
                      <details className="mt-1"><summary className="cursor-pointer text-muted">Recorded data</summary>
                        <pre className="mt-1 max-h-60 overflow-auto rounded bg-bg p-1.5 font-mono text-[10px] text-fg-2">{JSON.stringify(e.data, null, 2)}</pre></details>
                    )}
                  </div>
                ))}
              </>
            )}
          </aside>
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Decision summaries" />
          <div className="space-y-2 p-4 text-sm">
            <p><span className="text-muted">Retrieval decision:</span> {r.decision_reason ?? "—"}</p>
            {r.intent && <p><span className="text-muted">Intent:</span> {titleCase(r.intent)}</p>}
            {r.retrieval_sources.length > 0 && <p className="flex flex-wrap gap-1"><span className="text-muted">Sources:</span> {r.retrieval_sources.map((s) => <Badge key={s} tone="violet" icon={false}>{titleCase(s)}</Badge>)}</p>}
            {r.safeguard_overrides.length > 0 && <Notice tone="warning">Safeguard overrides: {r.safeguard_overrides.join("; ")}</Notice>}
            {Object.keys(r.tool_calls ?? {}).length > 0 && <p className="text-xs text-fg-2">Tool calls: {Object.entries(r.tool_calls).map(([k, v]) => `${k} ×${v}`).join(", ")}</p>}
          </div>
        </Card>
        <Card>
          <CardHeader title="ISREL relevance grades" description={`${r.relevant_count} kept · ${r.rejected_count} rejected`} />
          <div className="max-h-80 overflow-auto">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-surface text-muted"><tr><th scope="col" className="px-4 py-2">Evidence</th><th scope="col" className="px-2 py-2">Label</th><th scope="col" className="px-2 py-2">Score</th><th scope="col" className="px-4 py-2">Reason</th></tr></thead>
              <tbody className="divide-y divide-border">
                {r.relevance_grades.map((g) => (
                  <tr key={g.evidence_id}><td className="px-4 py-1.5 font-mono">{g.evidence_id}</td><td className="px-2"><Badge tone={statusTone(g.label)}>{titleCase(g.label)}</Badge></td><td className="px-2 tabular-nums">{g.score?.toFixed?.(2) ?? g.score}</td><td className="px-4 py-1.5 text-fg-2">{g.explanation}</td></tr>
                ))}
                {!r.relevance_grades.length && <tr><td colSpan={4} className="px-4 py-4 text-center text-muted">No evidence was graded (retrieval skipped).</td></tr>}
              </tbody>
            </table>
          </div>
        </Card>
        <Card>
          <CardHeader title="ISSUP claims" description={r.grounding_deterministic ? `Deterministic citation check: ${JSON.stringify(r.grounding_deterministic).slice(0, 120)}` : undefined} />
          <ul className="space-y-2 p-4 text-sm">
            {r.claims.map((c) => (
              <li key={c.claim_id} className="rounded-lg border border-border p-2.5">
                <div className="flex items-center gap-2"><Badge tone={statusTone(c.status)}>{titleCase(c.status)}</Badge>{c.cited_evidence.length > 0 && <span className="font-mono text-2xs text-muted">{c.cited_evidence.join(", ")}</span>}</div>
                <p className="mt-1">{c.text}</p>
                {c.explanation && <p className="mt-0.5 text-xs text-muted">{c.explanation}</p>}
              </li>
            ))}
            {!r.claims.length && <li className="text-center text-xs text-muted">No claims recorded.</li>}
          </ul>
        </Card>
        <Card>
          <CardHeader title="ISUSE feedback & model usage" />
          <div className="space-y-3 p-4 text-sm">
            {r.usefulness?.feedback ? <p>{String(r.usefulness.feedback)}</p> : <p className="text-muted">No usefulness feedback recorded.</p>}
            {r.limitations.length > 0 && <ul className="list-disc space-y-0.5 pl-4 text-xs text-fg-2">{r.limitations.map((l) => <li key={l}>{l}</li>)}</ul>}
            <table className="w-full text-left text-xs">
              <thead className="text-muted"><tr><th scope="col" className="py-1">Node</th><th scope="col">Calls</th><th scope="col">Prompt</th><th scope="col">Completion</th></tr></thead>
              <tbody className="divide-y divide-border">
                {byNode.map(([n, u]: [string, any]) => <tr key={n}><td className="py-1">{nodeLabel(n)}</td><td className="tabular-nums">{u.calls ?? u.llm_calls ?? "—"}</td><td className="tabular-nums">{fmtNum(u.prompt_tokens)}</td><td className="tabular-nums">{fmtNum(u.completion_tokens)}</td></tr>)}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  );
}
