"use client";
import { useQuery } from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo } from "react";
import { endpoints, qk } from "@/lib/api/endpoints";
import { useUiStore } from "@/stores/ui-store";

/**
 * Current workspace + repository. The URL (?repo=) wins, then the last selection. The ids are only hints:
 * the backend authorizes every request (an id the user cannot access simply returns 404).
 */
export function useRepoContext() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const { workspaceId, repositoryId, set } = useUiStore();
  const workspaces = useQuery({ queryKey: qk.workspaces, queryFn: endpoints.workspaces });
  const wsId = workspaces.data?.some((w) => w.id === workspaceId) ? workspaceId : workspaces.data?.[0]?.id ?? null;
  const repos = useQuery({ queryKey: qk.repos(wsId ?? undefined), queryFn: () => endpoints.repos(wsId ?? undefined), enabled: !!wsId,
    refetchInterval: (q) => (q.state.data?.some((r) => ["QUEUED", "RUNNING"].includes(r.latest_job?.status ?? "")) ? 5000 : false) });
  const urlRepo = params.get("repo");
  const repoId = urlRepo ?? (repos.data?.some((r) => r.id === repositoryId) ? repositoryId : repos.data?.[0]?.id ?? null);
  const repo = useMemo(() => repos.data?.find((r) => r.id === repoId) ?? null, [repos.data, repoId]);

  useEffect(() => {
    if (urlRepo && urlRepo !== repositoryId) set({ repositoryId: urlRepo });
  }, [urlRepo, repositoryId, set]);
  useEffect(() => {
    if (wsId && wsId !== workspaceId) set({ workspaceId: wsId });
  }, [wsId, workspaceId, set]);

  const selectRepo = useCallback((id: string) => {
    set({ repositoryId: id });
    const next = new URLSearchParams(params);
    next.set("repo", id);
    for (const k of ["thread", "path", "start", "end", "snapshot", "symbol", "sha", "message"]) next.delete(k);
    router.push(`${pathname}?${next}`);
  }, [params, pathname, router, set]);

  const selectWorkspace = useCallback((id: string) => {
    set({ workspaceId: id, repositoryId: null });
    router.push(pathname);
  }, [pathname, router, set]);

  return { workspaces, workspaceId: wsId, repos, repoId, repo, selectRepo, selectWorkspace };
}

/** Build an in-app link that keeps the repository selection. */
export const withRepo = (path: string, repoId: string | null | undefined, extra?: Record<string, string | number | null | undefined>) => {
  const p = new URLSearchParams();
  if (repoId) p.set("repo", repoId);
  for (const [k, v] of Object.entries(extra ?? {})) if (v != null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `${path}?${s}` : path;
};
