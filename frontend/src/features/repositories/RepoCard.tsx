"use client";
import { useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { ArrowUpRight, Boxes, FolderTree, GitBranch, MessageSquare, RefreshCw, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ConfirmDialog, Dialog, Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/overlays";
import { Badge, Label, Notice, statusTone } from "@/components/ui/primitives";
import { withRepo } from "@/hooks/use-repo-context";
import { errorMessage } from "@/lib/api/client";
import { endpoints } from "@/lib/api/endpoints";
import { fmtNum, relTime, shortSha, titleCase } from "@/lib/utils";
import { IndexingPipeline } from "@/features/indexing/IndexingPipeline";
import type { Repository } from "@/types/api";

export function RefreshDialog({ repo, open, onOpenChange }: { repo: Repository; open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [reindex, setReindex] = useState(false);
  const [busy, setBusy] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  const isZip = repo.source_kind === "ZIP";
  return (
    <Dialog open={open} onOpenChange={(o) => { onOpenChange(o); if (!o) { setJobId(null); setFile(null); } }} wide
      title={`Refresh ${repo.name}`}
      description={isZip ? "Upload a newer ZIP of this project. Only added, modified, renamed and deleted files are re-processed." : "Fetch the latest commit of the tracked branch and index only what changed."}>
      {jobId ? (
        <IndexingPipeline jobId={jobId} onDone={(j) => j.status === "SUCCEEDED" && toast.success(`${repo.name} refreshed`)} />
      ) : (
        <form className="space-y-4" onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            const r = await endpoints.refreshRepo(repo.id, { file: file ?? undefined, reindex });
            setJobId(r.job_id);
            qc.invalidateQueries({ queryKey: ["repos"] });
          } catch (err) {
            toast.error(errorMessage(err));
          } finally {
            setBusy(false);
          }
        }}>
          {isZip && (
            <div>
              <Label htmlFor="refresh-zip">New ZIP archive {repo.reindex_required ? "(optional)" : ""}</Label>
              <input id="refresh-zip" type="file" accept=".zip,application/zip" onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="block w-full text-sm text-fg-2 file:mr-3 file:rounded-md file:border file:border-border file:bg-surface-2 file:px-3 file:py-1.5 file:text-fg" />
            </div>
          )}
          <label className="flex items-start gap-2 text-sm text-fg-2">
            <input type="checkbox" className="mt-1 accent-violet-500" checked={reindex} onChange={(e) => setReindex(e.target.checked)} />
            Force a full re-index (needed after changing the embedding model)
          </label>
          {repo.reindex_required && <Notice tone="warning">The embedding configuration changed since this snapshot was built; a full re-index is required.</Notice>}
          <div className="flex justify-end">
            <Button type="submit" variant="primary" loading={busy} disabled={isZip && !file && !reindex}><RefreshCw className="size-4" /> Start refresh</Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

export function RepoCard({ repo, index = 0 }: { repo: Repository; index?: number }) {
  const router = useRouter();
  const qc = useQueryClient();
  const [refresh, setRefresh] = useState(false);
  const [del, setDel] = useState(false);
  const snap = repo.active_snapshot;
  const job = repo.latest_job;
  const indexing = job && ["QUEUED", "RUNNING"].includes(job.status);
  const ready = snap?.status === "READY";

  return (
    <motion.article initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: index * 0.04, duration: 0.3 }}
      className="group relative flex flex-col rounded-2xl border border-border bg-surface p-4 transition-colors hover:border-violet/40">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          <div className="grid size-10 shrink-0 place-items-center rounded-xl border border-border bg-bg-2 text-violet-text">
            {repo.source_kind === "ZIP" ? <Upload className="size-4.5" aria-hidden /> : <Boxes className="size-4.5" aria-hidden />}
          </div>
          <div className="min-w-0">
            <h3 className="truncate text-sm font-semibold"><Link href={withRepo("/explorer", repo.id)} className="hover:underline">{repo.name}</Link></h3>
            <p className="flex items-center gap-1 truncate font-mono text-2xs text-muted">
              <GitBranch className="size-3" aria-hidden /> {repo.branch ?? "—"} · {titleCase(repo.source_kind)}
            </p>
          </div>
        </div>
        <Menu>
          <MenuTrigger asChild><Button variant="ghost" size="icon-sm" aria-label={`Actions for ${repo.name}`}>⋯</Button></MenuTrigger>
          <MenuContent>
            <MenuItem onSelect={() => setRefresh(true)}><RefreshCw className="size-4" /> Refresh index</MenuItem>
            <MenuItem onSelect={() => router.push(withRepo("/git-history", repo.id))}><GitBranch className="size-4" /> Git history</MenuItem>
            <MenuItem danger onSelect={() => setDel(true)}><Trash2 className="size-4" /> Delete repository</MenuItem>
          </MenuContent>
        </Menu>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-1.5">
        {indexing ? <Badge tone="progress">Indexing {Math.round(job!.progress)}%</Badge> : <Badge tone={statusTone(snap?.status ?? repo.status)}>{titleCase(snap?.status ?? repo.status)}</Badge>}
        {!repo.git_history_available && <Badge tone="neutral" icon={false}>No Git history</Badge>}
        {repo.reindex_required && <Badge tone="warning">Re-index required</Badge>}
      </div>

      <dl className="mt-4 grid grid-cols-4 gap-2 text-center">
        {[["Files", snap?.file_count], ["Chunks", snap?.chunk_count], ["Symbols", snap?.symbol_count], ["Commits", snap?.commit_count]].map(([k, v]) => (
          <div key={k as string} className="rounded-lg bg-bg-2 px-1 py-2">
            <dt className="text-2xs text-muted">{k}</dt>
            <dd className="text-sm font-semibold tabular-nums">{fmtNum(v as number | undefined)}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 truncate font-mono text-2xs text-muted">
        {snap?.commit_sha ? `commit ${shortSha(snap.commit_sha)}` : snap ? `snapshot ${snap.id.slice(0, 8)}` : "not indexed yet"} · {relTime(snap?.published_at ?? snap?.created_at ?? repo.created_at)}
      </p>

      <div className="mt-4 flex gap-2">
        <Button asChild size="sm" variant="secondary" className="flex-1"><Link href={withRepo("/explorer", repo.id)}><FolderTree className="size-3.5" /> Open</Link></Button>
        <Button size="sm" variant="primary" className="flex-1" disabled={!ready} onClick={async () => {
          try {
            const c = await endpoints.createConversation(repo.id);
            qc.invalidateQueries({ queryKey: ["conversations"] });
            router.push(withRepo("/chat", repo.id, { thread: c.thread_id }));
          } catch (e) { toast.error(errorMessage(e)); }
        }}><MessageSquare className="size-3.5" /> Chat</Button>
        <Button asChild size="icon-sm" variant="ghost" className="h-8 w-8"><Link href={withRepo("/repositories", repo.id)} aria-label={`Manage ${repo.name}`}><ArrowUpRight className="size-4" /></Link></Button>
      </div>

      <RefreshDialog repo={repo} open={refresh} onOpenChange={setRefresh} />
      <ConfirmDialog open={del} onOpenChange={setDel} title={`Delete ${repo.name}?`} typeToConfirm={repo.name}
        description="This permanently removes the repository files, every snapshot, its Qdrant vectors, conversations and reflection reports. This cannot be undone."
        onConfirm={async () => {
          await endpoints.deleteRepo(repo.id);
          await qc.invalidateQueries({ queryKey: ["repos"] });
          await qc.invalidateQueries({ queryKey: ["conversations"] });
          toast.success(`${repo.name} deleted`);
        }} />
    </motion.article>
  );
}
