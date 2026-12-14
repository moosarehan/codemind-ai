"use client";
import { api } from "@/lib/api/client";
import type {
  ChatMessage, CommitDetail, CommitList, Conversation, GraphStructure, IssueItem, Job, PullRequestItem, ReflectionReport,
  Repository, Snapshot, SymbolT, TreeFile, User, Workspace,
} from "@/types/api";

/** Typed wrappers for the FastAPI contract (inspected from backend/app/api/*.py and /openapi.json). */
export const qk = {
  me: ["me"] as const,
  workspaces: ["workspaces"] as const,
  repos: (ws?: string) => ["repos", ws ?? "all"] as const,
  repo: (id: string) => ["repo", id] as const,
  snapshots: (id: string) => ["snapshots", id] as const,
  stats: (id: string, snap?: string) => ["stats", id, snap ?? "active"] as const,
  tree: (id: string, snap?: string) => ["tree", id, snap ?? "active"] as const,
  file: (id: string, path: string, snap?: string) => ["file", id, path, snap ?? "active"] as const,
  symbols: (id: string, q: string, snap?: string) => ["symbols", id, q, snap ?? "active"] as const,
  deps: (id: string, sym: string | null, depth: number) => ["deps", id, sym ?? "modules", depth] as const,
  commits: (id: string) => ["commits", id] as const,
  commit: (id: string, sha: string) => ["commit", id, sha] as const,
  issues: (id: string) => ["issues", id] as const,
  conversations: (repo?: string) => ["conversations", repo ?? "all"] as const,
  messages: (thread: string) => ["messages", thread] as const,
  reflection: (msg: string) => ["reflection", msg] as const,
  graph: ["graph-structure"] as const,
  job: (id: string) => ["job", id] as const,
  integrations: ["integrations"] as const,
  ready: ["ready"] as const,
};

export const endpoints = {
  me: () => api<User>("/api/auth/me"),
  workspaces: () => api<Workspace[]>("/api/workspaces"),
  createWorkspace: (name: string) => api<Workspace>("/api/workspaces", { method: "POST", json: { name } }),
  deleteWorkspace: (id: string) => api<void>(`/api/workspaces/${id}`, { method: "DELETE" }),
  repos: (ws?: string) => api<Repository[]>(`/api/repositories${ws ? `?workspace_id=${encodeURIComponent(ws)}` : ""}`),
  repo: (id: string) => api<Repository>(`/api/repositories/${id}`),
  deleteRepo: (id: string) => api<void>(`/api/repositories/${id}`, { method: "DELETE" }),
  /** Multipart (FastAPI Form/File fields): optional new ZIP for ZIP repositories, `reindex` to force a full rebuild. */
  refreshRepo: (id: string, opts: { file?: File; reindex?: boolean } = {}) => {
    const fd = new FormData();
    fd.append("reindex", String(!!opts.reindex));
    if (opts.file) fd.append("file", opts.file);
    return api<{ job_id: string; repository?: unknown }>(`/api/repositories/${id}/refresh`, { method: "POST", body: fd, timeoutMs: 600_000 });
  },
  snapshots: (id: string) => api<Snapshot[]>(`/api/repositories/${id}/snapshots`),
  stats: (id: string, snap?: string) => api<any>(`/api/repositories/${id}/statistics${snap ? `?snapshot_id=${snap}` : ""}`),
  tree: (id: string, snap?: string) =>
    api<{ files: TreeFile[]; snapshot_id: string; commit_sha: string | null }>(`/api/repositories/${id}/tree${snap ? `?snapshot_id=${snap}` : ""}`),
  file: (id: string, path: string, snap?: string) =>
    api<any>(`/api/repositories/${id}/file?${new URLSearchParams({ path, ...(snap ? { snapshot_id: snap } : {}) })}`),
  symbols: (id: string, q: string, limit = 30, snap?: string) =>
    api<{ items: SymbolT[] }>(`/api/repositories/${id}/symbols?${new URLSearchParams({ q, limit: String(limit), ...(snap ? { snapshot_id: snap } : {}) })}`),
  deps: (id: string, sym: string | null, depth: number) =>
    api<any>(`/api/repositories/${id}/dependencies${sym ? `?symbol_id=${encodeURIComponent(sym)}&depth=${depth}` : ""}`),
  commits: (id: string, limit = 200) => api<CommitList>(`/api/repositories/${id}/commits?limit=${limit}`),
  commit: (id: string, sha: string) => api<CommitDetail>(`/api/repositories/${id}/commits?sha=${encodeURIComponent(sha)}`),
  issues: (id: string) => api<{ issues: IssueItem[]; pull_requests: PullRequestItem[] }>(`/api/repositories/${id}/issues`),
  conversations: (repo?: string) =>
    api<{ items: Conversation[]; total: number }>(`/api/conversations?limit=100${repo ? `&repository_id=${encodeURIComponent(repo)}` : ""}`),
  createConversation: (repository_id: string, title?: string) =>
    api<Conversation>("/api/conversations", { method: "POST", json: { repository_id, ...(title ? { title } : {}) } }),
  updateConversation: (thread: string, body: { title?: string; snapshot_id?: string }) =>
    api<Conversation>(`/api/conversations/${thread}`, { method: "PATCH", json: body }),
  deleteConversation: (thread: string) => api<void>(`/api/conversations/${thread}`, { method: "DELETE" }),
  messages: (thread: string) => api<ChatMessage[]>(`/api/conversations/${thread}/messages`),
  reflection: (msg: string) => api<ReflectionReport>(`/api/reflection/${msg}`),
  graph: () => api<GraphStructure>("/api/graph/structure"),
  job: (id: string) => api<Job>(`/api/jobs/${id}`),
  cancelJob: (id: string) => api<Job>(`/api/jobs/${id}/cancel`, { method: "POST" }),
  integrations: () => api<any>("/api/integrations"),
  deleteCredential: (id: string) => api<void>(`/api/integrations/${id}`, { method: "DELETE" }),
  saveGithubToken: (token: string) => api<{ id: string }>("/api/integrations/github/token", { method: "POST", json: { token } }),
  githubOAuthStart: () => api<{ authorize_url: string }>("/api/integrations/github/oauth/start"),
  branches: (url: string, credential?: string) =>
    api<{ default_branch: string | null; branches: { name: string }[] }>(`/api/repositories/github/branches?${new URLSearchParams({ url, ...(credential ? { credential_id: credential } : {}) })}`, { timeoutMs: 90_000 }),
  nvidiaCheck: () => api<any>("/api/system/nvidia-check", { method: "POST", timeoutMs: 180_000 }),
  ready: () => api<any>("/api/ready"),
};
