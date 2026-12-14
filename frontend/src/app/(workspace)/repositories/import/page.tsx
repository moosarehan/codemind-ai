"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { FolderGit2 as Github, Check, FileArchive, KeyRound, Lock, ShieldAlert, UploadCloud } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useRef, useState, type DragEvent } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent } from "@/components/ui/overlays";
import { Card, ErrorNote, Input, Label, NativeSelect, Notice, PageHeader, Progress, Textarea } from "@/components/ui/primitives";
import { IndexingPipeline } from "@/features/indexing/IndexingPipeline";
import { useRepoContext, withRepo } from "@/hooks/use-repo-context";
import { api, ApiError, buildHeaders, errorMessage, parseError } from "@/lib/api/client";
import { endpoints, qk } from "@/lib/api/endpoints";
import { fmtBytes } from "@/lib/utils";

const MAX_UPLOAD_MB = 100; // mirrors the backend default MAX_UPLOAD_SIZE_MB; the backend enforces its own limit
type Mode = "zip" | "public" | "private";

/** XHR upload so we can show real byte progress and cancel; same-origin BFF, CSRF header included. */
function uploadZip(fd: FormData, onProgress: (p: number) => void, signal: AbortSignal) {
  return new Promise<{ job_id: string; repository: { id: string }; warnings?: string[] }>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/repositories/upload");
    buildHeaders({ method: "POST" }).forEach((v, k) => xhr.setRequestHeader(k, v));
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress((e.loaded / e.total) * 100);
    xhr.onload = async () => {
      if (xhr.status >= 200 && xhr.status < 300) return resolve(JSON.parse(xhr.responseText));
      reject(await parseError(new Response(xhr.responseText, { status: xhr.status, headers: { "content-type": "application/json" } })));
    };
    xhr.onerror = () => reject(new ApiError(0, "network", "Upload failed: network error"));
    xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
    signal.addEventListener("abort", () => xhr.abort());
    xhr.send(fd);
  });
}

function ImportInner() {
  const qc = useQueryClient();
  const router = useRouter();
  const params = useSearchParams();
  const { workspaces, workspaceId } = useRepoContext();
  const integrations = useQuery({ queryKey: qk.integrations, queryFn: endpoints.integrations });
  const [mode, setMode] = useState<Mode>(params.get("github") ? "private" : "zip");
  const [ws, setWs] = useState<string>("");
  const [name, setName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [lockfiles, setLockfiles] = useState(false);
  const [url, setUrl] = useState("");
  const [branches, setBranches] = useState<string[] | null>(null);
  const [branch, setBranch] = useState("");
  const [loadingBranches, setLoadingBranches] = useState(false);
  const [credential, setCredential] = useState("");
  const [token, setToken] = useState("");
  const [importIssues, setImportIssues] = useState(true);
  const [depth, setDepth] = useState("");
  const [excludes, setExcludes] = useState("");
  const [jira, setJira] = useState("");
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [uploadPct, setUploadPct] = useState<number | null>(null);
  const [result, setResult] = useState<{ jobId: string; repoId: string; warnings: string[] } | null>(null);
  const abort = useRef<AbortController | null>(null);
  const wsId = ws || workspaceId || "";
  const creds = (integrations.data?.credentials ?? []).filter((c: any) => c.provider === "GITHUB");

  function pickFile(f: File | null | undefined) {
    setError(null);
    if (!f) return;
    if (!/\.zip$/i.test(f.name)) return setError("Only .zip archives are accepted.");
    if (f.size > MAX_UPLOAD_MB * 1024 * 1024) return setError(`The archive is ${fmtBytes(f.size)}; the limit is ${MAX_UPLOAD_MB} MB.`);
    setFile(f);
  }

  async function loadBranches() {
    setError(null);
    setLoadingBranches(true);
    try {
      const r = await endpoints.branches(url.trim(), mode === "private" ? credential || undefined : undefined);
      setBranches(r.branches.map((b) => b.name));
      setBranch(r.default_branch ?? r.branches[0]?.name ?? "");
    } catch (e) {
      setBranches(null);
      setError(errorMessage(e));
    } finally {
      setLoadingBranches(false);
    }
  }

  async function submit() {
    setError(null);
    if (!consent) return setError("Authorize processing by the configured NVIDIA service before indexing (required by the backend).");
    if (!wsId) return setError("Select a workspace.");
    setBusy(true);
    abort.current = new AbortController();
    try {
      let res: { job_id: string; repository: { id: string }; warnings?: string[] };
      if (mode === "zip") {
        if (!file) throw new Error("Choose a .zip archive first.");
        const fd = new FormData();
        fd.append("workspace_id", wsId);
        fd.append("name", name);
        fd.append("external_processing_consent", "true");
        fd.append("include_lockfiles", String(lockfiles));
        fd.append("file", file);
        setUploadPct(0);
        res = await uploadZip(fd, setUploadPct, abort.current.signal);
      } else {
        if (!url.trim()) throw new Error("Enter a GitHub repository URL.");
        res = await api<{ job_id: string; repository: { id: string }; warnings?: string[] }>("/api/repositories/connect-github", {
          method: "POST", timeoutMs: 180_000, json: {
            workspace_id: wsId, url: url.trim(), branch: branch || null, name: name || null,
            credential_id: mode === "private" ? credential || null : null, external_processing_consent: true,
            import_github_issues: importIssues, history_depth: depth ? Number(depth) : null,
            exclude_patterns: excludes.split("\n").map((x) => x.trim()).filter(Boolean), jira_project_key: jira || null,
          },
        });
      }
      setResult({ jobId: res.job_id, repoId: res.repository.id, warnings: res.warnings ?? [] });
      qc.invalidateQueries({ queryKey: ["repos"] });
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") setError("Upload cancelled.");
      else setError(errorMessage(e));
    } finally {
      setBusy(false);
      setUploadPct(null);
    }
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    pickFile(e.dataTransfer.files?.[0]);
  };

  if (result) {
    return (
      <div className="mx-auto max-w-3xl space-y-5 p-4 md:p-6">
        <PageHeader eyebrow="Import" title="Indexing your repository" description="Progress below comes from the worker over Server-Sent Events." />
        {result.warnings.map((w) => <Notice key={w} tone="warning">{w}</Notice>)}
        <Card className="p-5">
          <IndexingPipeline jobId={result.jobId} onDone={(j) => {
            if (j.status === "SUCCEEDED") toast.success("Repository indexed and published");
            if (j.status === "FAILED") toast.error("Indexing failed. See the error above.");
          }} />
        </Card>
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => router.push(withRepo("/explorer", result.repoId))}>Open repository</Button>
          <Button variant="secondary" onClick={() => router.push(withRepo("/chat", result.repoId))}>Go to chat</Button>
          <Button variant="ghost" onClick={() => { setResult(null); setFile(null); setConsent(false); }}>Import another</Button>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6 p-4 md:p-6">
      <PageHeader eyebrow="Import" title="Import a repository" description="Upload a ZIP or connect GitHub. Indexing runs in the background worker; nothing in the repository is executed." />
      {params.get("github") === "connected" && <Notice>GitHub authorization completed. Select the stored credential below.</Notice>}

      <Tabs label="Import source" value={mode} onValueChange={(v) => { setMode(v as Mode); setError(null); setBranches(null); }}
        tabs={[{ value: "zip", label: <span className="flex items-center gap-1.5"><FileArchive className="size-3.5" /> ZIP upload</span> },
          { value: "public", label: <span className="flex items-center gap-1.5"><Github className="size-3.5" /> Public GitHub</span> },
          { value: "private", label: <span className="flex items-center gap-1.5"><Lock className="size-3.5" /> Private GitHub</span> }]}>
        <div className="mt-5 grid gap-4 sm:grid-cols-2">
          <div>
            <Label htmlFor="ws">Workspace</Label>
            <NativeSelect id="ws" value={wsId} onChange={(e) => setWs(e.target.value)}>{workspaces.data?.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</NativeSelect>
          </div>
          <div>
            <Label htmlFor="name">Display name (optional)</Label>
            <Input id="name" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
          </div>
        </div>

        <TabsContent value="zip" className="mt-4">
          <div onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={onDrop}
            className={`relative flex flex-col items-center gap-3 rounded-2xl border-2 border-dashed px-6 py-10 text-center transition-colors ${dragging ? "border-violet bg-violet/10" : "border-border bg-surface/50"}`}>
            <motion.div animate={dragging ? { y: -4, scale: 1.06 } : { y: 0, scale: 1 }} className="grid size-12 place-items-center rounded-2xl border border-border bg-bg-2 text-violet-text"><UploadCloud className="size-5" /></motion.div>
            <div className="text-sm">{file ? <><span className="font-medium">{file.name}</span> <span className="text-muted">({fmtBytes(file.size)})</span></> : "Drag a .zip here, or choose a file"}</div>
            <label className="cursor-pointer rounded-lg border border-border bg-surface px-3 py-1.5 text-xs hover:border-border-strong">
              Choose file
              <input type="file" accept=".zip,application/zip" aria-label="ZIP file" className="sr-only" onChange={(e) => pickFile(e.target.files?.[0])} />
            </label>
            <p className="max-w-md text-2xs text-muted">.zip only · up to {MAX_UPLOAD_MB} MB. Include the <code>.git</code> folder to enable Git history analysis; without it, history is marked unavailable (never invented).</p>
            <label className="flex items-center gap-2 text-xs text-fg-2"><input type="checkbox" checked={lockfiles} onChange={(e) => setLockfiles(e.target.checked)} /> Include dependency lockfiles</label>
          </div>
        </TabsContent>

        {(["public", "private"] as const).map((m) => (
          <TabsContent key={m} value={m} className="mt-4 space-y-4">
            {m === "private" && (
              <Card className="space-y-3 p-4">
                <div className="flex items-center gap-2 text-sm font-medium"><KeyRound className="size-4 text-violet-text" /> GitHub authorization (read-only)</div>
                <p className="text-xs text-fg-2">Use a fine-grained token with read-only <b>Contents</b>, <b>Metadata</b>, <b>Issues</b> and <b>Pull requests</b> permissions, or GitHub OAuth if the administrator configured it. Tokens are encrypted by the backend and never returned to the browser.</p>
                {integrations.data?.github_oauth_configured && (
                  <Button variant="secondary" size="sm" onClick={async () => {
                    try { window.location.assign((await endpoints.githubOAuthStart()).authorize_url); } catch (e) { setError(errorMessage(e)); }
                  }}><Github className="size-4" /> Connect with GitHub OAuth</Button>
                )}
                <form className="flex gap-2" onSubmit={async (e) => {
                  e.preventDefault();
                  try {
                    const c = await endpoints.saveGithubToken(token);
                    setToken("");
                    setCredential(c.id);
                    qc.invalidateQueries({ queryKey: qk.integrations });
                    toast.success("Token verified and stored");
                  } catch (err) { setError(errorMessage(err)); }
                }}>
                  <Input type="password" autoComplete="off" placeholder="Fine-grained GitHub token" aria-label="GitHub token" value={token} onChange={(e) => setToken(e.target.value)} />
                  <Button type="submit" variant="secondary" disabled={token.length < 20}>Save token</Button>
                </form>
                <div>
                  <Label htmlFor="cred">Stored credential</Label>
                  <NativeSelect id="cred" value={credential} onChange={(e) => setCredential(e.target.value)}>
                    <option value="">Select a stored GitHub credential…</option>
                    {creds.map((c: any) => <option key={c.id} value={c.id}>{c.account_login} ({c.scopes || "fine-grained"})</option>)}
                  </NativeSelect>
                  {!creds.length && <p className="mt-1 text-2xs text-muted">Not connected yet.</p>}
                </div>
              </Card>
            )}
            <div>
              <Label htmlFor={`url-${m}`}>Repository URL</Label>
              <div className="flex gap-2">
                <Input id={`url-${m}`} placeholder="https://github.com/owner/repo" value={url} onChange={(e) => { setUrl(e.target.value); setBranches(null); }} inputMode="url" />
                <Button variant="secondary" loading={loadingBranches} disabled={!url.trim() || (m === "private" && !credential)} onClick={loadBranches}>Load branches</Button>
              </div>
              <p className="mt-1 text-2xs text-muted">Only https://github.com URLs are accepted; the backend verifies access before cloning (hooks and submodules disabled).</p>
            </div>
            <AnimatePresence>
              {branches && (
                <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <Label htmlFor={`branch-${m}`}>Branch</Label>
                    <NativeSelect id={`branch-${m}`} value={branch} onChange={(e) => setBranch(e.target.value)}>{branches.map((b) => <option key={b}>{b}</option>)}</NativeSelect>
                  </div>
                  <div>
                    <Label htmlFor={`depth-${m}`}>History depth (commits, optional)</Label>
                    <Input id={`depth-${m}`} type="number" min={1} max={5000} placeholder="server default" value={depth} onChange={(e) => setDepth(e.target.value)} />
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
            <label className="flex items-center gap-2 text-sm text-fg-2"><input type="checkbox" checked={importIssues} onChange={(e) => setImportIssues(e.target.checked)} /> Import GitHub issues and pull requests</label>
            <div>
              <Label htmlFor={`ex-${m}`}>Extra exclusion patterns (gitignore syntax, one per line)</Label>
              <Textarea id={`ex-${m}`} className="h-20 font-mono text-xs" value={excludes} onChange={(e) => setExcludes(e.target.value)} />
            </div>
            {integrations.data?.jira_configured && (
              <div className="max-w-48"><Label htmlFor={`jira-${m}`}>Jira project key (optional)</Label><Input id={`jira-${m}`} value={jira} onChange={(e) => setJira(e.target.value)} maxLength={30} /></div>
            )}
          </TabsContent>
        ))}
      </Tabs>

      <Card className="border-warning/30 p-4">
        <div className="flex gap-3">
          <ShieldAlert className="mt-0.5 size-5 shrink-0 text-warning-text" aria-hidden />
          <div className="space-y-2 text-sm">
            <p className="font-medium">External processing authorization</p>
            <p className="text-xs text-fg-2">CodeMind sends repository content (code, docs, history, issues) to the <b>NVIDIA-hosted</b> embedding and text-generation APIs configured by your administrator. This processing is <b>not local</b>. Detected secrets are redacted first, but secret detection is best-effort and cannot catch every secret.</p>
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              <span>I authorize sending this repository&apos;s content, with detected secrets redacted, to the configured NVIDIA model service for embedding and answer generation.</span>
            </label>
          </div>
        </div>
      </Card>

      {error && <ErrorNote>{error}</ErrorNote>}
      {uploadPct != null && <div className="space-y-1"><div className="text-xs text-fg-2">Uploading… {Math.round(uploadPct)}%</div><Progress value={uploadPct} label="Upload progress" /></div>}
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" size="lg" loading={busy} onClick={submit} disabled={!consent || (mode === "zip" ? !file : !url.trim())}>
          <Check className="size-4" /> Import and index
        </Button>
        {busy && mode === "zip" && <Button variant="ghost" onClick={() => abort.current?.abort()}>Cancel upload</Button>}
        <Link href="/repositories" className="text-sm text-fg-2 hover:text-fg">Back to repositories</Link>
      </div>
    </div>
  );
}

export default function ImportPage() {
  return <Suspense><ImportInner /></Suspense>;
}
