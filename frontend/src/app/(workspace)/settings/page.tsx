"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useTheme } from "next-themes";
import { useState } from "react";
import { FolderGit2 as Github, KeyRound, Monitor, Moon, ShieldCheck, Sun, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/overlays";
import { Badge, Card, CardHeader, ErrorNote, Label, NativeSelect, Notice, PageHeader, Skeleton } from "@/components/ui/primitives";
import { useMe } from "@/features/auth/use-auth";
import { errorMessage } from "@/lib/api/client";
import { endpoints, qk } from "@/lib/api/endpoints";
import { cn, fmtDate, titleCase } from "@/lib/utils";
import { useUiStore, type MotionPref, type SceneQuality } from "@/stores/ui-store";

const SECTIONS = ["Account", "Appearance", "Repositories", "Service status", "Integrations", "Privacy"];

function Seg<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { v: T; l: React.ReactNode }[]; onChange: (v: T) => void }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-lg border border-border bg-bg-2 p-1">
      {options.map((o) => (
        <button key={o.v} role="radio" aria-checked={value === o.v} onClick={() => onChange(o.v)}
          className={cn("flex items-center gap-1.5 rounded-md px-3 py-1 text-xs", value === o.v ? "bg-surface text-fg shadow-sm" : "text-fg-2 hover:text-fg")}>{o.l}</button>
      ))}
    </div>
  );
}

export default function SettingsPage() {
  const qc = useQueryClient();
  const me = useMe();
  const { theme, setTheme } = useTheme();
  const ui = useUiStore();
  const ready = useQuery({ queryKey: qk.ready, queryFn: endpoints.ready, retry: false });
  const integ = useQuery({ queryKey: qk.integrations, queryFn: endpoints.integrations });
  const [check, setCheck] = useState<any>(null);
  const [checking, setChecking] = useState(false);
  const [disconnect, setDisconnect] = useState<any>(null);

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-4 md:p-6">
      <PageHeader title="Settings" description="Account, appearance, service status, integrations and privacy." />
      <nav aria-label="Settings sections" className="flex flex-wrap gap-1.5">
        {SECTIONS.map((s) => <a key={s} href={`#${s.toLowerCase().replace(/ /g, "-")}`} className="rounded-full border border-border px-3 py-1 text-xs text-fg-2 hover:border-violet/50 hover:text-fg">{s}</a>)}
      </nav>

      <Card id="account" className="scroll-mt-20">
        <CardHeader title="Account" />
        <div className="space-y-3 p-4 text-sm">
          {me.data ? (
            <dl className="grid grid-cols-[140px_1fr] gap-y-1.5">
              <dt className="text-muted">Name</dt><dd>{me.data.display_name}</dd>
              <dt className="text-muted">Email</dt><dd>{me.data.email}</dd>
              <dt className="text-muted">Role</dt><dd>{me.data.is_admin ? "Administrator" : "Member"}</dd>
            </dl>
          ) : <Skeleton className="h-16" />}
          <Notice>Password change, session management and account deletion are not supported by the CodeMind backend API, so they are not offered here. Logging out revokes the current session.</Notice>
        </div>
      </Card>

      <Card id="appearance" className="scroll-mt-20">
        <CardHeader title="Appearance" description="Stored only in this browser." />
        <div className="grid gap-5 p-4 sm:grid-cols-2">
          <div><Label>Theme</Label><Seg label="Theme" value={(theme ?? "dark") as "dark" | "light" | "system"} onChange={setTheme}
            options={[{ v: "dark", l: <><Moon className="size-3.5" /> Dark</> }, { v: "light", l: <><Sun className="size-3.5" /> Light</> }, { v: "system", l: <><Monitor className="size-3.5" /> System</> }]} /></div>
          <div><Label>Motion</Label><Seg<MotionPref> label="Motion" value={ui.motion} onChange={(v) => ui.set({ motion: v })}
            options={[{ v: "system", l: "System" }, { v: "full", l: "Full" }, { v: "reduced", l: "Reduced" }]} />
            <p className="mt-1 text-2xs text-muted">Reduced motion replaces 3D scenes with static renderings and disables animations.</p></div>
          <div><Label htmlFor="q3d">3D animation quality</Label>
            <NativeSelect id="q3d" className="w-64" value={ui.sceneQuality} onChange={(e) => ui.set({ sceneQuality: e.target.value as SceneQuality })}>
              <option value="auto">Auto (static image on phones)</option><option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
            </NativeSelect></div>
          <div><Label>Dashboard 3D constellation</Label><Seg label="Dashboard 3D" value={ui.show3d ? "on" : "off"} onChange={(v) => ui.set({ show3d: v === "on" })} options={[{ v: "on", l: "Shown" }, { v: "off", l: "Hidden" }]} /></div>
        </div>
      </Card>

      <Card id="repositories" className="scroll-mt-20">
        <CardHeader title="Repository settings" />
        <div className="space-y-2 p-4 text-sm text-fg-2">
          <p>Refresh, re-index, inspect snapshots and delete repositories from the <Link className="text-violet-text underline underline-offset-2" href="/repositories">Repositories</Link> page. Branch and exclusion patterns are chosen at import time.</p>
          <p className="text-xs text-muted">Snapshot retention: the backend keeps the latest READY snapshots (default 3) and never removes a snapshot that a conversation still references.</p>
        </div>
      </Card>

      <Card id="service-status" className="scroll-mt-20">
        <CardHeader title="Service status" description="Health of the backend services. Run a live check against the configured NVIDIA models; API keys are never sent to the browser."
          action={<Button size="sm" variant="secondary" loading={checking} onClick={async () => {
            setChecking(true);
            try { setCheck(await endpoints.nvidiaCheck()); } catch (e) { setCheck({ error: errorMessage(e) }); } finally { setChecking(false); }
          }}>Run live NVIDIA check</Button>} />
        <div className="space-y-4 p-4">
          <div className="flex flex-wrap gap-2 text-xs">
            {ready.data ? Object.entries(ready.data.checks ?? ready.data).filter(([, v]) => typeof v !== "object" || v === null || "ok" in (v as object)).map(([k, v]: [string, any]) => {
              const ok = typeof v === "object" ? v?.ok : v === true || v === "ok";
              return <Badge key={k} tone={ok ? "success" : "danger"}>{titleCase(k)}</Badge>;
            }) : ready.error ? <Badge tone="danger">API not ready</Badge> : <Skeleton className="h-6 w-48" />}
          </div>
          {check && (check.error ? <ErrorNote>{check.error}</ErrorNote> : <pre className="max-h-48 overflow-auto rounded-lg border border-border bg-bg-2 p-3 font-mono text-[11px]">{JSON.stringify(check, null, 2)}</pre>)}
        </div>
      </Card>

      <Card id="integrations" className="scroll-mt-20">
        <CardHeader title="Integrations" />
        <div className="space-y-3 p-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <Github className="size-4" /> GitHub OAuth <Badge tone={integ.data?.github_oauth_configured ? "success" : "neutral"}>{integ.data?.github_oauth_configured ? "Configured" : "Not configured"}</Badge>
            <span className="ml-3 flex items-center gap-2"><KeyRound className="size-4" /> Jira <Badge tone={integ.data?.jira_configured ? "success" : "neutral"}>{integ.data?.jira_configured ? "Configured" : "Not connected (optional)"}</Badge></span>
          </div>
          <ul className="divide-y divide-border rounded-lg border border-border">
            {integ.data?.credentials?.map((c: any) => (
              <li key={c.id} className="flex flex-wrap items-center gap-3 px-3 py-2 text-xs">
                <Badge tone="violet" icon={false}>{c.provider}</Badge><span className="text-fg">{c.account_login}</span><span className="text-muted">{c.scopes}</span><span className="text-muted">added {fmtDate(c.created_at)}</span>
                <Button size="sm" variant="ghost" className="ml-auto text-danger-text" onClick={() => setDisconnect(c)}><Trash2 className="size-3.5" /> Disconnect</Button>
              </li>
            ))}
            {integ.data && !integ.data.credentials?.length && <li className="px-3 py-3 text-xs text-muted">No stored credentials. Connect GitHub on the <Link href="/repositories/import" className="text-violet-text underline underline-offset-2">import page</Link>.</li>}
          </ul>
          <p className="text-xs text-muted">Revoked GitHub tokens are not rotated automatically; reconnect if a private import reports an authorization error.</p>
        </div>
      </Card>

      <Card id="privacy" className="scroll-mt-20">
        <CardHeader title="Privacy & data" />
        <div className="space-y-2 p-4 text-sm text-fg-2">
          <p className="flex items-start gap-2"><ShieldCheck className="mt-0.5 size-4 shrink-0 text-violet-text" /> Repository content is processed by NVIDIA-hosted embedding and text-generation APIs, only for repositories whose import you authorized. Processing is not local.</p>
          <p>Detected secrets are redacted before indexing and generation (best-effort; not every secret can be detected). Uploaded code is never executed.</p>
          <p>Deleting a repository removes its files, snapshots, Qdrant vectors, conversations and checkpoints. Deleting a conversation removes its messages and LangGraph state.</p>
          <p className="text-xs text-muted">This browser keeps only UI preferences in local storage; your session is an HttpOnly cookie and private data is held in memory and cleared on logout.</p>
        </div>
      </Card>

      <ConfirmDialog open={!!disconnect} onOpenChange={(o) => !o && setDisconnect(null)} title="Disconnect integration?" confirmLabel="Disconnect"
        description={`Removes the stored ${disconnect?.provider} credential for ${disconnect?.account_login}. Private repositories that use it can no longer be refreshed until you reconnect.`}
        onConfirm={async () => {
          await endpoints.deleteCredential(disconnect.id);
          await qc.invalidateQueries({ queryKey: qk.integrations });
          toast.success("Integration disconnected");
        }} />
    </div>
  );
}
