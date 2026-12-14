"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { Boxes, Plus, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardHeader, EmptyState, PageHeader, Skeleton, Stat, statusTone } from "@/components/ui/primitives";
import { RefreshDialog, RepoCard } from "@/features/repositories/RepoCard";
import { IndexingPipeline } from "@/features/indexing/IndexingPipeline";
import { useRepoContext } from "@/hooks/use-repo-context";
import { endpoints, qk } from "@/lib/api/endpoints";
import { fmtDate, fmtNum, shortSha, titleCase } from "@/lib/utils";

export default function RepositoriesPage() {
  const { repos, repo } = useRepoContext();
  const [refresh, setRefresh] = useState(false);
  const snaps = useQuery({ queryKey: qk.snapshots(repo?.id ?? ""), queryFn: () => endpoints.snapshots(repo!.id), enabled: !!repo });
  const stats = useQuery({ queryKey: qk.stats(repo?.id ?? ""), queryFn: () => endpoints.stats(repo!.id), enabled: !!repo?.active_snapshot && repo.active_snapshot.status === "READY" });
  const running = repo?.latest_job && ["QUEUED", "RUNNING"].includes(repo.latest_job.status);

  return (
    <div className="mx-auto max-w-7xl space-y-6 p-4 md:p-6">
      <PageHeader title="Repositories" description="Manage imported repositories, snapshots and indexing."
        actions={<Button asChild variant="primary"><Link href="/repositories/import"><Plus className="size-4" /> Import</Link></Button>} />
      {repos.isLoading && <div className="grid gap-3 sm:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-52" />)}</div>}
      {repos.data?.length === 0 && <EmptyState icon={<Boxes className="size-5" />} title="No repositories in this workspace" action={<Button asChild variant="primary"><Link href="/repositories/import">Import a repository</Link></Button>} />}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {repos.data?.map((r, i) => <RepoCard key={r.id} repo={r} index={i} />)}
      </div>

      {repo && (
        <section aria-labelledby="sel-h" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="sel-h" className="text-base font-semibold">{repo.name} <span className="text-sm font-normal text-muted">· details</span></h2>
            <Button variant="secondary" size="sm" onClick={() => setRefresh(true)}><RefreshCw className="size-3.5" /> Refresh index</Button>
          </div>
          {!repo.git_history_available && <p className="text-xs text-warning-text">Git history unavailable: {repo.git_history_note ?? "the upload did not contain a .git directory."}</p>}
          {running && <Card className="p-4"><IndexingPipeline jobId={repo.latest_job!.id} /></Card>}
          {stats.data && (
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              {Object.entries(stats.data.files_by_language ?? {}).sort((a, b) => (b[1] as number) - (a[1] as number)).slice(0, 4).map(([k, v]) => <Stat key={k} label={`${k} files`} value={fmtNum(v as number)} />)}
            </div>
          )}
          <Card>
            <CardHeader title="Snapshots" description="Conversations stay pinned to the snapshot they were started on. Old snapshots follow the retention settings." />
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="text-muted"><tr>{["Snapshot", "Commit", "Branch", "Status", "Files", "Chunks", "Symbols", "Embedding", "Published"].map((h) => <th key={h} scope="col" className="px-4 py-2 font-medium">{h}</th>)}</tr></thead>
                <tbody className="divide-y divide-border">
                  {snaps.data?.map((s) => (
                    <tr key={s.id} className={s.active ? "bg-violet/5" : ""}>
                      <td className="px-4 py-2 font-mono">{s.id.slice(0, 8)} {s.active && <Badge tone="violet" icon={false}>active</Badge>}</td>
                      <td className="px-4 py-2 font-mono">{shortSha(s.commit_sha)}</td>
                      <td className="px-4 py-2">{s.branch ?? "—"}</td>
                      <td className="px-4 py-2"><Badge tone={statusTone(s.status)}>{titleCase(s.status)}</Badge></td>
                      <td className="px-4 py-2 tabular-nums">{fmtNum(s.file_count)}</td>
                      <td className="px-4 py-2 tabular-nums">{fmtNum(s.chunk_count)}</td>
                      <td className="px-4 py-2 tabular-nums">{fmtNum(s.symbol_count)}</td>
                      <td className="px-4 py-2 font-mono">{s.embedding_model}{s.embedding_dimensions ? ` · ${s.embedding_dimensions}d` : ""}</td>
                      <td className="px-4 py-2">{fmtDate(s.published_at)}{s.history_truncated ? " · history truncated" : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {snaps.isLoading && <Skeleton className="m-4 h-10" />}
            </div>
          </Card>
          <RefreshDialog repo={repo} open={refresh} onOpenChange={setRefresh} />
        </section>
      )}
    </div>
  );
}
