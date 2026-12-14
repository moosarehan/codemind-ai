"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import { ChevronsLeft, ChevronsRight, LogOut, Monitor, Moon, MoreHorizontal, Plus, Sun } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { useState } from "react";
import { toast } from "sonner";
import { Logo, LogoMark } from "@/components/branding/Logo";
import { Button } from "@/components/ui/button";
import { Dialog, Menu, MenuContent, MenuItem, MenuLabel, MenuSeparator, MenuTrigger, Tooltip } from "@/components/ui/overlays";
import { Input, Label, NativeSelect } from "@/components/ui/primitives";
import { NAV } from "@/config/nav";
import { useLogout, useMe } from "@/features/auth/use-auth";
import { useRepoContext, withRepo } from "@/hooks/use-repo-context";
import { errorMessage } from "@/lib/api/client";
import { endpoints, qk } from "@/lib/api/endpoints";
import { cn } from "@/lib/utils";
import { useUiStore } from "@/stores/ui-store";

export function SidebarContent({ collapsed, onNavigate }: { collapsed: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const router = useRouter();
  const qc = useQueryClient();
  const { workspaces, workspaceId, repos, repoId, selectRepo, selectWorkspace } = useRepoContext();
  const me = useMe();
  const logout = useLogout();
  const { theme, setTheme } = useTheme();
  const convs = useQuery({ queryKey: qk.conversations(repoId ?? undefined), queryFn: () => endpoints.conversations(repoId ?? undefined), enabled: !!repoId });
  const [wsDialog, setWsDialog] = useState(false);
  const [wsName, setWsName] = useState("");
  const [creating, setCreating] = useState(false);

  async function newChat() {
    if (!repoId) return router.push("/repositories/import");
    try {
      const c = await endpoints.createConversation(repoId);
      await qc.invalidateQueries({ queryKey: ["conversations"] });
      router.push(withRepo("/chat", repoId, { thread: c.thread_id }));
      onNavigate?.();
    } catch (e) {
      toast.error(errorMessage(e));
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className={cn("flex h-14 items-center border-b border-border", collapsed ? "justify-center" : "px-4")}>
        <Link href="/dashboard" aria-label="CodeMind AI dashboard" className="rounded-md">
          {collapsed ? <LogoMark size={26} /> : <Logo size={26} />}
        </Link>
      </div>

      {!collapsed && (
        <div className="space-y-2 border-b border-border p-3">
          <div>
            <Label htmlFor="ws-select" className="mb-1 text-2xs uppercase tracking-wider text-muted">Workspace</Label>
            <div className="flex gap-1">
              <NativeSelect id="ws-select" value={workspaceId ?? ""} onChange={(e) => selectWorkspace(e.target.value)} className="h-8 text-xs">
                {workspaces.data?.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
              </NativeSelect>
              <Tooltip content="New workspace"><Button size="icon-sm" variant="ghost" className="h-8 w-8" aria-label="Create workspace" onClick={() => setWsDialog(true)}><Plus className="size-4" /></Button></Tooltip>
            </div>
          </div>
          <div>
            <Label htmlFor="repo-select" className="mb-1 text-2xs uppercase tracking-wider text-muted">Repository</Label>
            <NativeSelect id="repo-select" aria-label="Select repository" value={repoId ?? ""} onChange={(e) => e.target.value && selectRepo(e.target.value)} className="h-8 text-xs">
              {!repos.data?.length && <option value="">No repositories</option>}
              {repos.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </NativeSelect>
          </div>
          <Button variant="primary" size="sm" className="w-full" onClick={newChat} disabled={!repoId}><Plus className="size-3.5" /> New chat</Button>
        </div>
      )}

      <nav aria-label="Workspace" className="min-h-0 flex-1 overflow-y-auto p-2">
        <ul className="space-y-0.5">
          {NAV.map((item) => {
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            const href = item.needsRepo ? withRepo(item.href, repoId) : item.href;
            const link = (
              <Link href={href} onClick={onNavigate} aria-current={active ? "page" : undefined}
                className={cn("relative flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-sm transition-colors",
                  collapsed && "justify-center px-0", active ? "text-fg" : "text-fg-2 hover:bg-surface-2 hover:text-fg")}>
                {active && <motion.span layoutId="nav-active" className="absolute inset-0 rounded-lg border border-violet/40 bg-violet/10" transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }} />}
                <item.icon className={cn("relative size-4", active && "text-violet-text")} aria-hidden />
                {!collapsed && <span className="relative">{item.label}</span>}
              </Link>
            );
            return <li key={item.href}>{collapsed ? <Tooltip content={item.label} side="right">{link}</Tooltip> : link}</li>;
          })}
        </ul>

        {!collapsed && !!convs.data?.items.length && (
          <div className="mt-5">
            <div className="px-2.5 pb-1 text-2xs uppercase tracking-wider text-muted">Recent conversations</div>
            <ul className="space-y-0.5">
              {convs.data.items.slice(0, 6).map((c) => (
                <li key={c.thread_id}>
                  <Link href={withRepo("/chat", c.repository_id, { thread: c.thread_id })} onClick={onNavigate}
                    className="block truncate rounded-md px-2.5 py-1 text-xs text-fg-2 hover:bg-surface-2 hover:text-fg">{c.title}</Link>
                </li>
              ))}
            </ul>
          </div>
        )}
      </nav>

      <div className={cn("border-t border-border p-2", collapsed && "flex justify-center")}>
        <Menu>
          <MenuTrigger asChild>
            <button className={cn("flex w-full items-center gap-2 rounded-lg p-1.5 text-left hover:bg-surface-2", collapsed && "w-auto")} aria-label="Account menu">
              <span className="grid size-7 shrink-0 place-items-center rounded-full bg-gradient-to-br from-violet to-cyan text-xs font-semibold text-white">
                {(me.data?.display_name ?? "?").slice(0, 1).toUpperCase()}
              </span>
              {!collapsed && (
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-xs font-medium">{me.data?.display_name ?? "…"}</span>
                  <span className="block truncate text-2xs text-muted">{me.data?.email}</span>
                </span>
              )}
              {!collapsed && <MoreHorizontal className="size-4 text-muted" aria-hidden />}
            </button>
          </MenuTrigger>
          <MenuContent align="start">
            <MenuLabel>Theme</MenuLabel>
            <MenuItem onSelect={() => setTheme("dark")}><Moon className="size-4" /> Dark {theme === "dark" && "✓"}</MenuItem>
            <MenuItem onSelect={() => setTheme("light")}><Sun className="size-4" /> Light {theme === "light" && "✓"}</MenuItem>
            <MenuItem onSelect={() => setTheme("system")}><Monitor className="size-4" /> System {theme === "system" && "✓"}</MenuItem>
            <MenuSeparator />
            <MenuItem onSelect={() => router.push("/settings")}>Settings</MenuItem>
            <MenuItem danger onSelect={() => void logout()}><LogOut className="size-4" /> Log out</MenuItem>
          </MenuContent>
        </Menu>
      </div>

      <Dialog open={wsDialog} onOpenChange={setWsDialog} title="Create workspace" description="Workspaces isolate repositories and conversations.">
        <form onSubmit={async (e) => {
          e.preventDefault();
          setCreating(true);
          try {
            const w = await endpoints.createWorkspace(wsName.trim());
            await qc.invalidateQueries({ queryKey: qk.workspaces });
            selectWorkspace(w.id);
            setWsDialog(false);
            setWsName("");
            toast.success(`Workspace “${w.name}” created`);
          } catch (err) {
            toast.error(errorMessage(err));
          } finally {
            setCreating(false);
          }
        }}>
          <Label htmlFor="ws-name">Name</Label>
          <Input id="ws-name" value={wsName} onChange={(e) => setWsName(e.target.value)} maxLength={120} required autoFocus />
          <div className="mt-4 flex justify-end"><Button type="submit" variant="primary" loading={creating} disabled={!wsName.trim()}>Create</Button></div>
        </form>
      </Dialog>
    </div>
  );
}

export function Sidebar() {
  const collapsed = useUiStore((s) => s.sidebarCollapsed);
  const set = useUiStore((s) => s.set);
  return (
    <aside className={cn("relative hidden shrink-0 border-r border-border bg-bg-2/70 transition-[width] duration-300 md:block", collapsed ? "w-[60px]" : "w-64")} aria-label="Sidebar">
      <SidebarContent collapsed={collapsed} />
      <button onClick={() => set({ sidebarCollapsed: !collapsed })} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!collapsed}
        className="absolute -right-3 top-16 z-10 grid size-6 place-items-center rounded-full border border-border bg-surface text-muted shadow hover:text-fg">
        {collapsed ? <ChevronsRight className="size-3.5" /> : <ChevronsLeft className="size-3.5" />}
      </button>
    </aside>
  );
}
