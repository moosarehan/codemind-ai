"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { Boxes, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { EmptyState, Skeleton } from "@/components/ui/primitives";
import { useRepoContext } from "@/hooks/use-repo-context";
import type { Repository } from "@/types/api";

/** Renders children only when a repository is selected (and, optionally, has a READY snapshot). */
export function RequireRepo({ children, needReady = true }: { children: (repo: Repository) => ReactNode; needReady?: boolean }) {
  const { repos, repo, repoId } = useRepoContext();
  if (repos.isLoading) return <div className="p-6"><Skeleton className="h-40" /></div>;
  if (!repos.data?.length) {
    return (
      <div className="p-6">
        <EmptyState icon={<Boxes className="size-5" />} title="No repositories yet" description="Import a repository to use this page."
          action={<Button asChild variant="primary"><Link href="/repositories/import">Import repository</Link></Button>} />
      </div>
    );
  }
  if (!repo) {
    return <div className="p-6"><EmptyState title="Repository not available" description={repoId ? "It does not exist or you do not have access to it." : "Select a repository in the sidebar."} /></div>;
  }
  if (needReady && repo.active_snapshot?.status !== "READY") {
    const job = repo.latest_job;
    return (
      <div className="p-6">
        <EmptyState icon={<Loader2 className="size-5 animate-spin" />} title={`${repo.name} has no ready snapshot yet`}
          description={job && ["QUEUED", "RUNNING"].includes(job.status) ? `Indexing: ${job.stage ?? "queued"} (${Math.round(job.progress)}%). This page becomes available when the snapshot is published.` : "Indexing has not completed. Check the repository page for details."}
          action={<Button asChild variant="secondary"><Link href={`/repositories?repo=${repo.id}`}>View indexing status</Link></Button>} />
      </div>
    );
  }
  return <>{children(repo)}</>;
}
