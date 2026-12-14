"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Group as PanelGroup, Panel, Separator as PanelResizeHandle } from "react-resizable-panels";
import { ExternalLink, FlaskConical, GitCommitHorizontal, Hash, Import, Info, Search, X } from "lucide-react";
import { Badge, ErrorNote, Input, Notice, Skeleton } from "@/components/ui/primitives";
import { CodeViewer } from "@/features/explorer/CodeViewer";
import { FileTree } from "@/features/explorer/FileTree";
import { RequireRepo } from "@/features/repositories/RequireRepo";
import { withRepo } from "@/hooks/use-repo-context";
import { endpoints, qk } from "@/lib/api/endpoints";
import { isGitHubUrl } from "@/lib/security/safe-url";
import { cn, fmtBytes, fmtDate, shortSha, titleCase } from "@/lib/utils";
import type { Repository } from "@/types/api";

function useIsDesktop() {
  const [d, setD] = useState(true);
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1024px)");
    const u = () => setD(mq.matches);
    u();
    mq.addEventListener("change", u);
    return () => mq.removeEventListener("change", u);
  }, []);
  return d;
}

function Explorer({ repo }: { repo: Repository }) {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const desktop = useIsDesktop();
  const path = params.get("path");
  const snapshot = params.get("snapshot") ?? undefined;
  const start = Number(params.get("start")) || null;
  const end = Number(params.get("end")) || start;
  const [filter, setFilter] = useState("");
  const [symQ, setSymQ] = useState("");
  const [tabs, setTabs] = useState<string[]>([]);
  const [mobilePane, setMobilePane] = useState<"files" | "code" | "info">(path ? "code" : "files");

  const tree = useQuery({ queryKey: qk.tree(repo.id, snapshot), queryFn: () => endpoints.tree(repo.id, snapshot) });
  const file = useQuery({ queryKey: qk.file(repo.id, path ?? "", snapshot), queryFn: () => endpoints.file(repo.id, path!, snapshot), enabled: !!path });
  const syms = useQuery({ queryKey: qk.symbols(repo.id, symQ, snapshot), queryFn: () => endpoints.symbols(repo.id, symQ, 30, snapshot), enabled: symQ.trim().length >= 2 });

  // The open file is always shown as a tab (derived during render, no effect needed).
  const shownTabs = path && !tabs.includes(path) ? [...tabs.slice(-7), path] : tabs;

  function open(p: string, s?: number, e?: number) {
    const n = new URLSearchParams(params);
    n.set("path", p);
    if (s) { n.set("start", String(s)); n.set("end", String(e ?? s)); } else { n.delete("start"); n.delete("end"); }
    router.push(`${pathname}?${n}`);
    setTabs((t) => (t.includes(p) ? t : [...shownTabs.filter((x) => x !== p).slice(-7), p]));
    setMobilePane("code");
  }
  function closeTab(p: string) {
    const rest = shownTabs.filter((t) => t !== p);
    setTabs(rest);
    if (p === path) {
      const n = new URLSearchParams(params);
      if (rest.length) n.set("path", rest[rest.length - 1]); else n.delete("path");
      n.delete("start"); n.delete("end");
      router.push(`${pathname}?${n}`);
    }
  }

  const left = (
    <div className="flex h-full flex-col">
      <div className="space-y-2 border-b border-border p-2">
        <div className="relative"><Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
          <Input aria-label="Filter files" placeholder="Filter files…" className="h-8 pl-8 text-xs" value={filter} onChange={(e) => setFilter(e.target.value)} /></div>
        <div className="relative"><Hash className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
          <Input aria-label="Search symbols" placeholder="Search symbols…" className="h-8 pl-8 text-xs" value={symQ} onChange={(e) => setSymQ(e.target.value)} /></div>
      </div>
      {symQ.trim().length >= 2 && (
        <ul className="max-h-56 overflow-auto border-b border-border py-1 text-xs" aria-label="Symbol results">
          {syms.isLoading && <li className="px-3 py-1 text-muted">Searching…</li>}
          {syms.data?.items.map((s) => (
            <li key={s.id}><button onClick={() => open(s.file_path, s.start_line, s.end_line)} className="w-full truncate px-3 py-1 text-left hover:bg-surface-2">
              <span className="text-violet-text">{s.name}</span> <span className="text-muted">{s.symbol_type} · {s.file_path}:{s.start_line}</span></button></li>
          ))}
          {syms.data?.items.length === 0 && <li className="px-3 py-1 text-muted">No symbols</li>}
        </ul>
      )}
      <div className="min-h-0 flex-1">
        {tree.isLoading ? <div className="space-y-1 p-2">{Array.from({ length: 10 }).map((_, i) => <Skeleton key={i} className="h-5" />)}</div>
          : tree.error ? <ErrorNote className="m-2">{(tree.error as Error).message}</ErrorNote>
            : <FileTree files={tree.data?.files ?? []} selected={path} onSelect={(p) => open(p)} filter={filter} />}
      </div>
      <div className="border-t border-border px-3 py-1.5 font-mono text-2xs text-muted">{tree.data?.files.length ?? 0} files · {shortSha(tree.data?.commit_sha)}</div>
    </div>
  );

  const center = (
    <div className="flex h-full min-w-0 flex-col">
      {shownTabs.length > 0 && (
        <div role="tablist" aria-label="Open files" className="flex overflow-x-auto border-b border-border bg-bg-2">
          {shownTabs.map((t) => (
            <div key={t} className={cn("group flex shrink-0 items-center gap-1 border-r border-border pl-3 pr-1 text-xs", t === path ? "bg-bg text-fg" : "text-muted hover:text-fg")}>
              <button role="tab" aria-selected={t === path} onClick={() => open(t)} className="py-2 font-mono">{t.split("/").pop()}</button>
              <button onClick={() => closeTab(t)} aria-label={`Close ${t}`} className="grid size-5 place-items-center rounded opacity-60 hover:bg-surface-2 hover:opacity-100"><X className="size-3" /></button>
            </div>
          ))}
        </div>
      )}
      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 border-b border-border px-3 py-1.5 text-xs text-fg-2">
        <span className="truncate font-mono text-fg">{path ?? "No file selected"}</span>
        {start && <Badge tone="violet" icon={false}>cited lines {start}–{end}</Badge>}
        <span className="font-mono text-muted">snapshot {shortSha(file.data?.commit_sha ?? tree.data?.commit_sha) !== "—" ? shortSha(file.data?.commit_sha ?? tree.data?.commit_sha) : (file.data?.snapshot_id ?? tree.data?.snapshot_id ?? "").slice(0, 8)}</span>
        {snapshot && <Badge tone="warning">historical snapshot</Badge>}
        {file.data?.source_url && isGitHubUrl(file.data.source_url) && (
          <a className="inline-flex items-center gap-1 text-violet-text hover:underline" target="_blank" rel="noopener noreferrer" href={`${file.data.source_url}${start ? `#L${start}-L${end}` : ""}`}>
            GitHub @ {shortSha(file.data.commit_sha, 7)} <ExternalLink className="size-3" /></a>
        )}
      </div>
      <div className="min-h-0 flex-1">
        {!path && <div className="grid h-full place-items-center p-6 text-center text-sm text-muted">Choose a file from the tree, search a symbol, press Ctrl+K, or open a citation from a chat answer.</div>}
        {path && file.isLoading && <Skeleton className="h-full rounded-none" />}
        {file.error && <ErrorNote className="m-4">{(file.error as Error).message}</ErrorNote>}
        {file.data && <CodeViewer path={`${repo.id}/${file.data.snapshot_id}/${file.data.path}`} content={file.data.content} language={file.data.is_document_text ? "markdown" : file.data.language} highlight={start ? { start, end: end ?? start } : null} />}
      </div>
    </div>
  );

  const d = file.data;
  const right = (
    <div className="h-full space-y-5 overflow-auto p-3 text-xs">
      {!d ? <p className="text-muted">File details appear here.</p> : (
        <>
          <section>
            <h3 className="mb-1.5 flex items-center gap-1.5 font-semibold text-fg"><Info className="size-3.5" /> File</h3>
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-fg-2">
              <dt className="text-muted">Category</dt><dd>{titleCase(d.category)}</dd>
              <dt className="text-muted">Language</dt><dd>{d.language ?? "unknown"}</dd>
              <dt className="text-muted">Size</dt><dd>{fmtBytes(d.size)} · {d.line_count} lines</dd>
              <dt className="text-muted">Parse</dt><dd>{d.parse_status}{d.parse_error ? ` (${d.parse_error})` : ""}</dd>
            </dl>
            {d.secrets_redacted > 0 && <Notice tone="warning" className="mt-2">{d.secrets_redacted} secret-like value(s) redacted in this view and in the index.</Notice>}
            {d.is_document_text && <Notice className="mt-2">Showing text extracted by Docling from a binary document.</Notice>}
          </section>
          <section>
            <h3 className="mb-1.5 flex items-center gap-1.5 font-semibold text-fg"><Hash className="size-3.5" /> Symbols ({d.symbols.filter((s: any) => s.symbol_type !== "module").length})</h3>
            <ul className="space-y-0.5">
              {d.symbols.filter((s: any) => s.symbol_type !== "module").map((s: any) => (
                <li key={s.id} className="flex items-center gap-1">
                  <button onClick={() => open(path!, s.start_line, s.end_line)} className="min-w-0 flex-1 truncate text-left text-violet-text hover:underline">
                    <span className="text-muted">{s.symbol_type}</span> {s.name} <span className="text-muted">:{s.start_line}</span></button>
                  <Link href={withRepo("/dependencies", repo.id, { symbol: s.id })} className="shrink-0 text-muted hover:text-fg" aria-label={`Dependencies of ${s.name}`}>deps</Link>
                </li>
              ))}
            </ul>
          </section>
          <section>
            <h3 className="mb-1.5 flex items-center gap-1.5 font-semibold text-fg"><Import className="size-3.5" /> Imports</h3>
            {!d.imports.length && <p className="text-muted">None detected.</p>}
            <ul className="space-y-0.5 font-mono">{d.imports.map((i: any) => <li key={`${i.local}${i.line}`} className="truncate text-fg-2">{i.local} <span className="text-muted">←</span> {i.target}</li>)}</ul>
          </section>
          <section>
            <h3 className="mb-1.5 flex items-center gap-1.5 font-semibold text-fg"><FlaskConical className="size-3.5" /> Related tests</h3>
            {!d.related_tests.length && <p className="text-muted">None found in the dependency graph.</p>}
            {d.related_tests.map((t: any) => <button key={t.qualified_name} onClick={() => open(t.file_path, t.start_line)} className="block w-full truncate text-left text-violet-text hover:underline">{t.qualified_name}</button>)}
          </section>
          <section>
            <h3 className="mb-1.5 flex items-center gap-1.5 font-semibold text-fg"><GitCommitHorizontal className="size-3.5" /> Commits touching this file</h3>
            {!d.commits.length && <p className="text-muted">{repo.git_history_available ? "None recorded." : "Git history unavailable for this repository."}</p>}
            {d.commits.map((c: any) => (
              <Link key={c.sha} href={withRepo("/git-history", repo.id, { sha: c.sha })} className="block truncate py-0.5 hover:text-fg">
                <span className="font-mono text-violet-text">{shortSha(c.sha, 8)}</span> <span className="text-fg-2">{c.message}</span> <span className="text-muted">{fmtDate(c.committed_at)}</span>
              </Link>
            ))}
          </section>
        </>
      )}
    </div>
  );

  if (!desktop) {
    return (
      <div className="flex h-full flex-col">
        <div role="tablist" aria-label="Explorer panes" className="flex border-b border-border">
          {(["files", "code", "info"] as const).map((p) => (
            <button key={p} role="tab" aria-selected={mobilePane === p} onClick={() => setMobilePane(p)}
              className={cn("flex-1 py-2 text-xs capitalize", mobilePane === p ? "border-b-2 border-violet text-fg" : "text-muted")}>{p}</button>
          ))}
        </div>
        <div className="min-h-0 flex-1">{mobilePane === "files" ? left : mobilePane === "code" ? center : right}</div>
      </div>
    );
  }
  return (
    <PanelGroup orientation="horizontal" className="h-full">
      <Panel defaultSize="20" minSize="14" className="border-r border-border bg-bg-2/50">{left}</Panel>
      <PanelResizeHandle className="w-1 bg-transparent transition-colors hover:bg-violet/40" aria-label="Resize file tree" />
      <Panel defaultSize="58" minSize="30">{center}</Panel>
      <PanelResizeHandle className="w-1 bg-transparent transition-colors hover:bg-violet/40" aria-label="Resize details" />
      <Panel defaultSize="22" minSize="14" collapsible className="border-l border-border bg-bg-2/50">{right}</Panel>
    </PanelGroup>
  );
}

export default function ExplorerPage() {
  return <Suspense><div className="h-full"><RequireRepo>{(repo) => <Explorer repo={repo} />}</RequireRepo></div></Suspense>;
}
