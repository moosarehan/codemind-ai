"use client";
import { motion } from "motion/react";
import { ExternalLink, FileCode2, FileText, GitCommitHorizontal, GitPullRequest, Network, TicketCheck } from "lucide-react";
import Link from "next/link";
import { withRepo } from "@/hooks/use-repo-context";
import { isGitHubUrl } from "@/lib/security/safe-url";
import { shortSha } from "@/lib/utils";
import type { CitationT } from "@/types/api";

/**
 * Where a citation opens. Code/doc citations open the in-app viewer pinned to the cited snapshot (never a newer
 * version); commits open the history explorer; issues/PRs link out only to github.com.
 */
export function citationTarget(repoId: string, c: CitationT): { href?: string; external?: string } {
  if (c.source_type === "GIT_HISTORY" && c.commit_sha) return { href: withRepo("/git-history", repoId, { sha: c.commit_sha }) };
  if (c.source_type === "ISSUE" || c.source_type === "PULL_REQUEST") {
    if (c.url && isGitHubUrl(c.url)) return { external: c.url };
    return { href: withRepo("/git-history", repoId, { tab: "issues" }) };
  }
  if (c.file_path) {
    return { href: withRepo("/explorer", repoId, { path: c.file_path, start: c.start_line, end: c.end_line ?? c.start_line, snapshot: c.snapshot_id }) };
  }
  return {};
}

function Icon({ c }: { c: CitationT }) {
  const t = c.source_type;
  if (t === "GIT_HISTORY") return <GitCommitHorizontal className="size-3.5" aria-hidden />;
  if (t === "PULL_REQUEST") return <GitPullRequest className="size-3.5" aria-hidden />;
  if (t === "ISSUE") return <TicketCheck className="size-3.5" aria-hidden />;
  if (t === "DEPENDENCY") return <Network className="size-3.5" aria-hidden />;
  if (t === "DOCUMENTATION") return <FileText className="size-3.5" aria-hidden />;
  return <FileCode2 className="size-3.5" aria-hidden />;
}

export function CitationList({ repoId, citations, activeNumber }: { repoId: string; citations: CitationT[]; activeNumber?: number | null }) {
  if (!citations.length) return null;
  return (
    <ol className="mt-3 space-y-1 border-t border-border pt-2.5" aria-label="Sources">
      {citations.map((c, i) => {
        const t = citationTarget(repoId, c);
        const body = (
          <>
            <span className="font-mono text-[10px] font-semibold text-violet-text">[{c.number}]</span>
            <span className="text-muted"><Icon c={c} /></span>
            <span className="min-w-0 truncate">{c.label}</span>
            {c.commit_sha && c.source_type !== "GIT_HISTORY" && <span className="shrink-0 font-mono text-[10px] text-muted">@{shortSha(c.commit_sha, 7)}</span>}
          </>
        );
        return (
          <motion.li key={c.number} id={`cite-${c.number}`} initial={{ opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.03 }}
            className={`flex items-center gap-1.5 rounded-md px-1.5 py-0.5 text-xs ${activeNumber === c.number ? "bg-violet/15" : ""}`}>
            {t.href ? <Link href={t.href} className="flex min-w-0 items-center gap-1.5 text-fg-2 hover:text-fg hover:underline">{body}</Link>
              : t.external ? <a href={t.external} target="_blank" rel="noopener noreferrer" className="flex min-w-0 items-center gap-1.5 text-fg-2 hover:text-fg hover:underline">{body}<ExternalLink className="size-3 shrink-0" /></a>
                : <span className="flex min-w-0 items-center gap-1.5 text-fg-2">{body}</span>}
            {c.url && isGitHubUrl(c.url) && c.source_type !== "ISSUE" && c.source_type !== "PULL_REQUEST" && (
              <a href={c.url} target="_blank" rel="noopener noreferrer" className="ml-auto shrink-0 text-[10px] text-muted hover:text-fg" aria-label={`Open citation ${c.number} on GitHub`}>GitHub</a>
            )}
          </motion.li>
        );
      })}
    </ol>
  );
}
