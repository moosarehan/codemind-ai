"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Suspense, useState } from "react";
import { Activity } from "lucide-react";
import { Badge, Card, CardHeader, EmptyState, PageHeader, Skeleton } from "@/components/ui/primitives";
import { KIND_META, answerKind } from "@/features/self-rag/nodes";
import { RequireRepo } from "@/features/repositories/RequireRepo";
import { withRepo } from "@/hooks/use-repo-context";
import { endpoints, qk } from "@/lib/api/endpoints";
import { cn, fmtMs, relTime } from "@/lib/utils";
import type { Repository } from "@/types/api";

/** Browse recorded reflection reports: pick a conversation, then an answer. */
function Reflections({ repo }: { repo: Repository }) {
  const convs = useQuery({ queryKey: qk.conversations(repo.id), queryFn: () => endpoints.conversations(repo.id) });
  const [thread, setThread] = useState<string | null>(null);
  const active = thread ?? convs.data?.items[0]?.thread_id ?? null;
  const msgs = useQuery({ queryKey: qk.messages(active ?? ""), queryFn: () => endpoints.messages(active!), enabled: !!active });
  const answers = (msgs.data ?? []).filter((m) => m.role === "assistant" && m.reflection);
  const questions = new Map<string, string>();
  (msgs.data ?? []).forEach((m, i, arr) => { if (m.role === "assistant") questions.set(m.id, [...arr.slice(0, i)].reverse().find((x) => x.role === "user")?.content ?? ""); });

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-4 md:p-6">
      <PageHeader title="Self-RAG reflections" description={`Recorded workflow runs for ${repo.name}. Each answer keeps its own reflection report.`} />
      {convs.data?.items.length === 0 ? <EmptyState icon={<Activity className="size-5" />} title="No conversations yet" description="Ask a question in AI Chat; its reflection report will appear here." /> : (
        <div className="grid gap-4 md:grid-cols-[260px_1fr]">
          <Card className="max-h-[70vh] overflow-auto p-2">
            {convs.isLoading && <Skeleton className="h-24" />}
            {convs.data?.items.map((c) => (
              <button key={c.thread_id} onClick={() => setThread(c.thread_id)} className={cn("block w-full truncate rounded-lg px-2.5 py-1.5 text-left text-xs", c.thread_id === active ? "bg-violet/12 text-fg" : "text-fg-2 hover:bg-surface-2")}>
                {c.title}<span className="block text-[10px] text-muted">{relTime(c.updated_at)}</span>
              </button>
            ))}
          </Card>
          <Card>
            <CardHeader title="Answers" />
            <ul className="divide-y divide-border">
              {msgs.isLoading && <li className="p-4"><Skeleton className="h-12" /></li>}
              {answers.map((m) => {
                const k = answerKind(m.reflection, m.status);
                return (
                  <li key={m.id}>
                    <Link href={withRepo(`/reflections/${m.id}`, repo.id)} className="block px-4 py-3 hover:bg-surface-2">
                      <p className="truncate text-sm text-fg">{questions.get(m.id) || "Question"}</p>
                      <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
                        <Badge tone={KIND_META[k].tone}>{KIND_META[k].label}</Badge>
                        <span>{m.reflection!.route.length} nodes · {m.reflection!.llm_calls} LLM calls · {fmtMs(m.reflection!.latency_ms)}</span>
                      </div>
                    </Link>
                  </li>
                );
              })}
              {msgs.data && !answers.length && <li className="px-4 py-6 text-center text-xs text-muted">No answers with reflection reports in this conversation.</li>}
            </ul>
          </Card>
        </div>
      )}
    </div>
  );
}

export default function ReflectionsPage() {
  return <Suspense><RequireRepo>{(repo) => <Reflections repo={repo} />}</RequireRepo></Suspense>;
}
