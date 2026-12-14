"use client";
import { useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip as RTooltip, XAxis, YAxis } from "recharts";
import { Boxes, Database, FileCode2, GitCommitHorizontal, Hash, MessageSquare, Plus } from "lucide-react";
import { Reveal } from "@/components/animations/Reveal";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardHeader, EmptyState, ErrorNote, PageHeader, Skeleton, Stat, statusTone } from "@/components/ui/primitives";
import { RepoCard } from "@/features/repositories/RepoCard";
import { useSceneSupport } from "@/components/three/support";
import { useRepoContext, withRepo } from "@/hooks/use-repo-context";
import { endpoints, qk } from "@/lib/api/endpoints";
import { fmtNum, relTime, titleCase } from "@/lib/utils";
import { useUiStore } from "@/stores/ui-store";

const Constellation = dynamic(() => import("@/components/three/RepositoryConstellation").then((m) => m.RepositoryConstellation), { ssr: false });

export default function DashboardPage() {
  const { repos, workspaceId, workspaces } = useRepoContext();
  const convs = useQuery({ queryKey: qk.conversations(), queryFn: () => endpoints.conversations() });
  const show3d = useUiStore((s) => s.show3d);
  const set = useUiStore((s) => s.set);
  const { webgl, reduced } = useSceneSupport();
  const [lost, setLost] = useState(false);
  const list = repos.data ?? [];
  const ws = workspaces.data?.find((w) => w.id === workspaceId);

  const totals = list.reduce((a, r) => {
    const s = r.active_snapshot;
    if (s?.status === "READY") a.indexed += 1;
    a.files += s?.file_count ?? 0;
    a.chunks += s?.chunk_count ?? 0;
    a.symbols += s?.symbol_count ?? 0;
    a.commits += s?.commit_count ?? 0;
    return a;
  }, { indexed: 0, files: 0, chunks: 0, symbols: 0, commits: 0 });
  const chart = list.filter((r) => r.active_snapshot).map((r) => ({ name: r.name.length > 14 ? `${r.name.slice(0, 13)}…` : r.name, Files: r.active_snapshot!.file_count, Symbols: r.active_snapshot!.symbol_count, Chunks: r.active_snapshot!.chunk_count }));
  const jobs = list.map((r) => ({ repo: r, job: r.latest_job })).filter((x) => x.job).sort((a, b) => (b.job!.created_at > a.job!.created_at ? 1 : -1));

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-4 md:p-6">
      <PageHeader eyebrow={ws?.name ?? "Workspace"} title="Repository intelligence"
        description="Live figures from your indexed snapshots. Nothing on this page is estimated."
        actions={<Button asChild variant="primary"><Link href="/repositories/import"><Plus className="size-4" /> Import repository</Link></Button>} />

      {repos.error && <ErrorNote>{(repos.error as Error).message}</ErrorNote>}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {repos.isLoading ? Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-20" />) : (
          <>
            <Stat icon={<Boxes className="size-3" />} label="Repositories" value={fmtNum(list.length)} hint={`${totals.indexed} indexed`} />
            <Stat icon={<FileCode2 className="size-3" />} label="Indexed files" value={fmtNum(totals.files)} />
            <Stat icon={<Database className="size-3" />} label="Chunks" value={fmtNum(totals.chunks)} />
            <Stat icon={<Hash className="size-3" />} label="Symbols" value={fmtNum(totals.symbols)} />
            <Stat icon={<GitCommitHorizontal className="size-3" />} label="Commits" value={fmtNum(totals.commits)} />
            <Stat icon={<MessageSquare className="size-3" />} label="Conversations" value={convs.data ? fmtNum(convs.data.total) : "—"} />
          </>
        )}
      </div>

      {!repos.isLoading && list.length === 0 ? (
        <EmptyState icon={<Boxes className="size-5" />} title="No repositories yet" description="Import a ZIP or a GitHub repository to start indexing. You will see live progress from the worker."
          action={<Button asChild variant="primary"><Link href="/repositories/import">Import your first repository</Link></Button>} />
      ) : (
        <div className="grid gap-4 xl:grid-cols-[1.5fr_1fr]">
          <Reveal>
            <Card>
              <CardHeader title="Index composition" description="Files, symbols and chunks per repository (active snapshot)." />
              <div className="h-64 p-3">
                {chart.length ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chart} margin={{ left: -10, right: 8, top: 8 }}>
                      <CartesianGrid stroke="var(--cm-border)" vertical={false} />
                      <XAxis dataKey="name" stroke="var(--cm-muted)" fontSize={11} tickLine={false} />
                      <YAxis stroke="var(--cm-muted)" fontSize={11} tickLine={false} axisLine={false} />
                      <RTooltip contentStyle={{ background: "var(--cm-surface)", border: "1px solid var(--cm-border)", borderRadius: 10, fontSize: 12 }} cursor={{ fill: "rgba(139,92,246,0.08)" }} />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Bar dataKey="Files" fill="#22d3ee" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="Symbols" fill="#8b5cf6" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="Chunks" fill="#6366f1" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : <Skeleton className="h-full" />}
              </div>
            </Card>
          </Reveal>
          <Reveal delay={0.05}>
            <Card className="flex h-full flex-col">
              <CardHeader title="Repository constellation" description="Node size reflects indexed chunks. Select a node to open it."
                action={<Button size="sm" variant="ghost" onClick={() => set({ show3d: !show3d })} aria-pressed={show3d}>{show3d ? "Hide 3D" : "Show 3D"}</Button>} />
              <div className="relative min-h-56 flex-1">
                {show3d && webgl && !reduced && !lost && list.length > 0 ? <Constellation repos={list} onContextLost={() => setLost(true)} />
                  : <p className="p-4 text-xs text-muted">{!webgl ? "WebGL is unavailable in this browser." : reduced ? "3D is paused because reduced motion is on." : lost ? "The 3D context was lost." : "3D view hidden."} Use the list below.</p>}
              </div>
              <ul className="max-h-36 overflow-auto border-t border-border p-2 text-xs" aria-label="Repositories (list view)">
                {list.map((r) => (
                  <li key={r.id}><Link className="flex justify-between rounded-md px-2 py-1 hover:bg-surface-2" href={withRepo("/explorer", r.id)}><span>{r.name}</span><span className="text-muted">{fmtNum(r.active_snapshot?.chunk_count)} chunks</span></Link></li>
                ))}
              </ul>
            </Card>
          </Reveal>
        </div>
      )}

      {list.length > 0 && (
        <section aria-labelledby="repos-h">
          <h2 id="repos-h" className="mb-3 text-sm font-semibold">Repositories</h2>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {list.map((r, i) => <RepoCard key={r.id} repo={r} index={i} />)}
          </div>
        </section>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Recent conversations" />
          <ul className="divide-y divide-border">
            {convs.isLoading && <li className="p-4"><Skeleton className="h-10" /></li>}
            {convs.data?.items.slice(0, 8).map((c) => (
              <li key={c.thread_id}>
                <Link href={withRepo("/chat", c.repository_id, { thread: c.thread_id })} className="flex items-center justify-between gap-3 px-4 py-2.5 hover:bg-surface-2">
                  <span className="min-w-0"><span className="block truncate text-sm">{c.title}</span><span className="text-2xs text-muted">{c.repository_name} · {c.message_count} messages</span></span>
                  <span className="shrink-0 text-2xs text-muted">{relTime(c.updated_at)}</span>
                </Link>
              </li>
            ))}
            {convs.data && !convs.data.items.length && <li className="px-4 py-6 text-center text-xs text-muted">No conversations yet.</li>}
          </ul>
        </Card>
        <Card>
          <CardHeader title="Indexing jobs" description="Latest job per repository." />
          <ul className="divide-y divide-border">
            {jobs.map(({ repo, job }) => (
              <li key={job!.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                <span className="min-w-0">
                  <span className="block truncate text-sm">{repo.name}</span>
                  <span className="font-mono text-2xs text-muted">{titleCase(job!.job_type)} · {relTime(job!.created_at)}{job!.attempts > 1 ? ` · attempt ${job!.attempts}` : ""}</span>
                </span>
                <Badge tone={statusTone(job!.status)}>{titleCase(job!.status)}{["RUNNING", "QUEUED"].includes(job!.status) ? ` ${Math.round(job!.progress)}%` : ""}</Badge>
              </li>
            ))}
            {!jobs.length && <li className="px-4 py-6 text-center text-xs text-muted">No jobs.</li>}
          </ul>
        </Card>
      </div>
    </div>
  );
}
