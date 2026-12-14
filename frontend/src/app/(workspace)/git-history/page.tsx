"use client";
import { useQuery } from "@tanstack/react-query";
import { motion } from "motion/react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { ExternalLink, FileCode2, GitBranch, GitCommitHorizontal, GitPullRequest, MessageSquare, Search, TicketCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, Segmented } from "@/components/ui/overlays";
import { Badge, EmptyState, ErrorNote, Input, Label, Notice, Skeleton } from "@/components/ui/primitives";
import { DiffViewer } from "@/features/git-history/DiffViewer";
import { RequireRepo } from "@/features/repositories/RequireRepo";
import { withRepo } from "@/hooks/use-repo-context";
import { endpoints, qk } from "@/lib/api/endpoints";
import { isGitHubUrl } from "@/lib/security/safe-url";
import { cn, fmtDate, shortSha, titleCase } from "@/lib/utils";
import type { Repository } from "@/types/api";

function History({ repo }: { repo: Repository }) {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const sha = params.get("sha");
  const tab = params.get("tab") ?? "commits";
  const [q, setQ] = useState("");
  const [fileFilter, setFileFilter] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [inline, setInline] = useState(false);
  const list = useQuery({ queryKey: qk.commits(repo.id), queryFn: () => endpoints.commits(repo.id) });
  const detail = useQuery({ queryKey: qk.commit(repo.id, sha ?? ""), queryFn: () => endpoints.commit(repo.id, sha!), enabled: !!sha });
  const issues = useQuery({ queryKey: qk.issues(repo.id), queryFn: () => endpoints.issues(repo.id) });

  const setP = (patch: Record<string, string | null>) => {
    const n = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) (v == null ? n.delete(k) : n.set(k, v));
    router.push(`${pathname}?${n}`);
  };

  const commits = useMemo(() => (list.data?.items ?? []).filter((c) => {
    if (q && !`${c.sha} ${c.message} ${c.author_name ?? ""}`.toLowerCase().includes(q.toLowerCase())) return false;
    const d = c.committed_at ? c.committed_at.slice(0, 10) : "";
    if (from && d < from) return false;
    if (to && d > to) return false;
    return true;
  }), [list.data, q, from, to]);

  const files = (detail.data?.files ?? []).filter((f) => !fileFilter || f.path.toLowerCase().includes(fileFilter.toLowerCase()));
  const unavailable = list.data && !list.data.history_available;

  return (
    <div className="flex h-full flex-col lg:flex-row">
      <aside className="flex max-h-[50vh] shrink-0 flex-col border-b border-border lg:max-h-none lg:w-[380px] lg:border-b-0 lg:border-r" aria-label="Commit timeline">
        <div className="border-b border-border p-3">
          <Tabs label="History sections" value={tab} onValueChange={(v) => setP({ tab: v })}
            tabs={[{ value: "commits", label: <span className="flex items-center gap-1"><GitCommitHorizontal className="size-3.5" /> Commits</span> },
              { value: "issues", label: <span className="flex items-center gap-1"><TicketCheck className="size-3.5" /> Issues & PRs</span> }]}>
            <TabsContent value="commits" className="mt-3 space-y-2">
              <div className="relative"><Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
                <Input aria-label="Search commits" placeholder="Search message, SHA, author…" className="h-8 pl-8 text-xs" value={q} onChange={(e) => setQ(e.target.value)} /></div>
              <div className="grid grid-cols-2 gap-2">
                <div><Label htmlFor="from" className="mb-0.5">From</Label><Input id="from" type="date" className="h-8 text-xs" value={from} onChange={(e) => setFrom(e.target.value)} /></div>
                <div><Label htmlFor="to" className="mb-0.5">To</Label><Input id="to" type="date" className="h-8 text-xs" value={to} onChange={(e) => setTo(e.target.value)} /></div>
              </div>
            </TabsContent>
            <TabsContent value="issues" />
          </Tabs>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {list.isLoading && <div className="space-y-2 p-3">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-12" />)}</div>}
          {list.error && <ErrorNote className="m-3">{(list.error as Error).message}</ErrorNote>}
          {unavailable && <Notice tone="warning" className="m-3">Git history is unavailable: {list.data?.history_note ?? "the repository was uploaded without its .git directory."} CodeMind never invents commits.</Notice>}
          {list.data?.history_available && list.data.history_note && <Notice className="m-3">{list.data.history_note}</Notice>}
          {tab === "commits" ? (
            <ol className="relative ml-5 border-l border-border py-2" aria-label="Commits">
              {commits.map((c, i) => (
                <motion.li key={c.sha} initial={{ opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: Math.min(i, 20) * 0.015 }} className="relative mb-1 ml-3 mr-2">
                  <span className={cn("absolute -left-[17.5px] top-3 size-2.5 rounded-full border-2 border-bg", sha && c.sha.startsWith(sha) ? "bg-cyan" : "bg-violet")} aria-hidden />
                  <button onClick={() => setP({ sha: c.sha, tab: "commits" })} aria-current={sha && c.sha.startsWith(sha) ? "true" : undefined}
                    className={cn("w-full rounded-lg px-2.5 py-2 text-left text-xs hover:bg-surface-2", sha && c.sha.startsWith(sha) && "bg-violet/10")}>
                    <span className="block truncate text-fg">{c.message}</span>
                    <span className="mt-0.5 block truncate text-[10px] text-muted">
                      <span className="font-mono text-violet-text">{shortSha(c.sha, 8)}</span> · {c.author_name ?? "unknown"} · {fmtDate(c.committed_at)} · {c.files_changed} files <span className="text-success-text">+{c.insertions}</span> <span className="text-danger-text">−{c.deletions}</span>
                    </span>
                  </button>
                </motion.li>
              ))}
              {list.data?.history_available && !commits.length && <li className="ml-3 py-4 text-xs text-muted">No commits match.</li>}
            </ol>
          ) : (
            <ul className="space-y-2 p-3 text-xs">
              {issues.isLoading && <Skeleton className="h-20" />}
              {issues.data?.issues.map((i) => (
                <li key={i.external_id} className="rounded-lg border border-border bg-surface p-2.5">
                  <div className="flex items-start gap-1.5"><TicketCheck className="mt-0.5 size-3.5 shrink-0 text-violet-text" aria-hidden />
                    <span className="font-medium text-fg">{i.external_id} {i.title}</span>{i.state && <Badge tone="neutral" icon={false} className="ml-auto shrink-0">{i.state}</Badge>}</div>
                  <p className="mt-1 line-clamp-3 whitespace-pre-wrap text-fg-2">{i.body}</p>
                  {i.linked_commits?.length ? <div className="mt-1.5 flex flex-wrap gap-1">Commits: {i.linked_commits.map((s) => <button key={s} onClick={() => setP({ sha: s, tab: "commits" })} className="font-mono text-violet-text hover:underline">{shortSha(s, 8)}</button>)}</div> : null}
                  {i.url && isGitHubUrl(i.url) && <a href={i.url} target="_blank" rel="noopener noreferrer" className="mt-1 inline-flex items-center gap-1 text-muted hover:text-fg">GitHub <ExternalLink className="size-3" /></a>}
                </li>
              ))}
              {issues.data?.pull_requests.map((p) => (
                <li key={p.number} className="rounded-lg border border-border bg-surface p-2.5">
                  <div className="flex items-start gap-1.5"><GitPullRequest className="mt-0.5 size-3.5 shrink-0 text-cyan" aria-hidden /><span className="font-medium text-fg">PR #{p.number} {p.title}</span>{p.state && <Badge tone="neutral" icon={false} className="ml-auto shrink-0">{p.merged_at ? "merged" : p.state}</Badge>}</div>
                  <p className="mt-1 line-clamp-3 whitespace-pre-wrap text-fg-2">{p.body}</p>
                </li>
              ))}
              {issues.data && !issues.data.issues.length && !issues.data.pull_requests.length && <li className="py-4 text-center text-muted">No issues or pull requests were imported for this repository.</li>}
            </ul>
          )}
        </div>
      </aside>

      <section className="min-w-0 flex-1 overflow-y-auto p-4 md:p-6" aria-label="Commit details">
        {!sha ? <EmptyState icon={<GitBranch className="size-5" />} title={unavailable ? "No history to show" : "Select a commit"} description={unavailable ? undefined : "Choose a commit from the timeline to see its changes, diffs and linked issues."} />
          : detail.isLoading ? <div className="space-y-3"><Skeleton className="h-16" /><Skeleton className="h-64" /></div>
            : detail.error ? <ErrorNote>{(detail.error as Error).message}</ErrorNote>
              : detail.data && (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h1 className="whitespace-pre-wrap text-base font-semibold text-fg">{detail.data.message}</h1>
                      <p className="mt-1 text-xs text-muted">
                        <span className="font-mono text-fg-2">{detail.data.sha}</span> · {detail.data.author_name ?? "unknown"} · {fmtDate(detail.data.committed_at)} · parents {detail.data.parents.map((p) => shortSha(p, 8)).join(", ") || "none"}
                      </p>
                    </div>
                    <div className="flex gap-2">
                      {detail.data.url && isGitHubUrl(detail.data.url) && <Button asChild variant="ghost" size="sm"><a href={detail.data.url} target="_blank" rel="noopener noreferrer">GitHub <ExternalLink className="size-3" /></a></Button>}
                      <Button variant="primary" size="sm" onClick={() => router.push(withRepo("/chat", repo.id, { q: `What changed in commit ${detail.data!.sha.slice(0, 12)} ("${detail.data!.message.split("\n")[0]}") and why?` }))}>
                        <MessageSquare className="size-3.5" /> Ask AI about this commit</Button>
                    </div>
                  </div>
                  <Notice>The commit message and linked issues are the documented intent. Any explanation beyond them in an AI answer is inference and is labelled as such.</Notice>
                  {(detail.data.related_issues.length > 0 || detail.data.related_pull_requests.length > 0) && (
                    <div className="flex flex-wrap gap-1.5 text-xs">
                      {detail.data.related_issues.map((i) => <Badge key={i.external_id} tone="violet" icon={false}>{i.external_id} {i.title}</Badge>)}
                      {detail.data.related_pull_requests.map((p) => <Badge key={p.number} tone="info" icon={false}>PR #{p.number} {p.title}</Badge>)}
                    </div>
                  )}
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="relative"><FileCode2 className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
                      <Input aria-label="Filter changed files" placeholder="Filter files…" className="h-8 w-56 pl-8 text-xs" value={fileFilter} onChange={(e) => setFileFilter(e.target.value)} /></div>
                    <Segmented label="Diff mode" value={inline ? "inline" : "split"} onValueChange={(v) => setInline(v === "inline")} options={[{ value: "split", label: "Side by side" }, { value: "inline", label: "Inline" }]} />
                    <span className="text-xs text-muted">{files.length} of {detail.data.files.length} files</span>
                  </div>
                  {files.map((f) => (
                    <div key={f.path} className="space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <Badge tone={f.change_type === "D" || f.change_type === "DELETED" ? "danger" : f.change_type === "A" || f.change_type === "ADDED" ? "success" : "neutral"} icon={false}>{titleCase(f.change_type)}</Badge>
                        {f.change_type === "D" || f.change_type === "DELETED" ? <span className="font-mono text-fg-2">{f.path}</span>
                          : <Link className="font-mono text-violet-text hover:underline" href={withRepo("/explorer", repo.id, { path: f.path })}>{f.path}</Link>}
                        {f.old_path && <span className="text-muted">renamed from {f.old_path}</span>}
                        <span className="text-success-text">+{f.additions}</span><span className="text-danger-text">−{f.deletions}</span>
                      </div>
                      {f.diff ? <DiffViewer diff={f.diff} path={f.path} inline={inline} /> : <p className="text-xs text-muted">No textual diff recorded (binary or too large).</p>}
                    </div>
                  ))}
                </div>
              )}
      </section>
    </div>
  );
}

export default function GitHistoryPage() {
  return <Suspense><div className="h-full"><RequireRepo>{(repo) => <History repo={repo} />}</RequireRepo></div></Suspense>;
}
