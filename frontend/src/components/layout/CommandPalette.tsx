"use client";
import { Command } from "cmdk";
import { Dialog as D } from "radix-ui";
import { AnimatePresence, motion } from "motion/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Boxes, FileCode2, Hash, MessageSquare, Moon, Plus, Settings, Sun } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { useDeferredValue, useState } from "react";
import { toast } from "sonner";
import { NAV } from "@/config/nav";
import { useRepoContext, withRepo } from "@/hooks/use-repo-context";
import { errorMessage } from "@/lib/api/client";
import { endpoints, qk } from "@/lib/api/endpoints";

const itemCls = "flex cursor-default items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-fg-2 data-[selected=true]:bg-violet/12 data-[selected=true]:text-fg";
const groupCls = "[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pb-1 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:text-2xs [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-muted";

/** Ctrl/Cmd+K command palette. All data comes from the user's own authorized API calls. */
export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const router = useRouter();
  const qc = useQueryClient();
  const { setTheme, resolvedTheme } = useTheme();
  const { repos, repoId } = useRepoContext();
  const [q, setQ] = useState("");
  const dq = useDeferredValue(q.trim());
  const convs = useQuery({ queryKey: qk.conversations(), queryFn: () => endpoints.conversations(), enabled: open });
  const tree = useQuery({ queryKey: qk.tree(repoId ?? ""), queryFn: () => endpoints.tree(repoId!), enabled: open && !!repoId && repos.data?.find((r) => r.id === repoId)?.active_snapshot?.status === "READY" });
  const syms = useQuery({ queryKey: qk.symbols(repoId ?? "", dq), queryFn: () => endpoints.symbols(repoId!, dq, 12), enabled: open && !!repoId && dq.length >= 2 });

  const go = (href: string) => {
    onOpenChange(false);
    setQ("");
    router.push(href);
  };
  const files = dq.length >= 1 ? (tree.data?.files ?? []).filter((f) => f.path.toLowerCase().includes(dq.toLowerCase())).slice(0, 12) : [];

  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <D.Portal forceMount>
            <D.Overlay asChild forceMount><motion.div className="fixed inset-0 z-50 bg-black/55 backdrop-blur-[2px]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }} /></D.Overlay>
            <D.Content asChild forceMount aria-describedby={undefined}>
              <motion.div className="cm-glass fixed left-1/2 top-[12vh] z-50 w-[calc(100vw-1.5rem)] max-w-xl -translate-x-1/2 overflow-hidden rounded-2xl border border-border shadow-2xl"
                initial={{ opacity: 0, scale: 0.97, y: -8 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={{ opacity: 0, scale: 0.98 }} transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}>
                <D.Title className="sr-only">Command palette</D.Title>
                <Command label="Command palette" shouldFilter loop>
                  <Command.Input value={q} onValueChange={setQ} placeholder="Type a command, page, file, symbol or conversation…"
                    className="h-12 w-full border-b border-border bg-transparent px-4 text-sm text-fg outline-none placeholder:text-muted" />
                  <Command.List className="max-h-[60vh] overflow-y-auto p-1.5">
                    <Command.Empty className="px-3 py-6 text-center text-sm text-muted">No results.</Command.Empty>
                    <Command.Group heading="Actions" className={groupCls}>
                      <Command.Item className={itemCls} onSelect={async () => {
                        if (!repoId) return go("/repositories/import");
                        try {
                          const c = await endpoints.createConversation(repoId);
                          await qc.invalidateQueries({ queryKey: ["conversations"] });
                          go(withRepo("/chat", repoId, { thread: c.thread_id }));
                        } catch (e) { toast.error(errorMessage(e)); }
                      }}><Plus className="size-4" /> New chat</Command.Item>
                      <Command.Item className={itemCls} onSelect={() => go("/repositories/import")}><Plus className="size-4" /> Import repository</Command.Item>
                      <Command.Item className={itemCls} onSelect={() => { setTheme(resolvedTheme === "dark" ? "light" : "dark"); onOpenChange(false); }}>
                        {resolvedTheme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />} Toggle theme
                      </Command.Item>
                      <Command.Item className={itemCls} onSelect={() => go("/settings")}><Settings className="size-4" /> Open settings</Command.Item>
                    </Command.Group>
                    <Command.Group heading="Pages" className={groupCls}>
                      {NAV.map((n) => (
                        <Command.Item key={n.href} value={`page ${n.label}`} className={itemCls} onSelect={() => go(n.needsRepo ? withRepo(n.href, repoId) : n.href)}>
                          <n.icon className="size-4" /> {n.label}
                        </Command.Item>
                      ))}
                    </Command.Group>
                    {!!repos.data?.length && (
                      <Command.Group heading="Repositories" className={groupCls}>
                        {repos.data.map((r) => (
                          <Command.Item key={r.id} value={`repo ${r.name}`} className={itemCls} onSelect={() => go(withRepo("/explorer", r.id))}>
                            <Boxes className="size-4" /> {r.name} <span className="ml-auto font-mono text-2xs text-muted">{r.branch ?? r.source_kind}</span>
                          </Command.Item>
                        ))}
                      </Command.Group>
                    )}
                    {!!convs.data?.items.length && (
                      <Command.Group heading="Conversations" className={groupCls}>
                        {convs.data.items.slice(0, 30).map((c) => (
                          <Command.Item key={c.thread_id} value={`chat ${c.title} ${c.repository_name ?? ""}`} className={itemCls}
                            onSelect={() => go(withRepo("/chat", c.repository_id, { thread: c.thread_id }))}>
                            <MessageSquare className="size-4" /> <span className="truncate">{c.title}</span>
                            <span className="ml-auto shrink-0 text-2xs text-muted">{c.repository_name}</span>
                          </Command.Item>
                        ))}
                      </Command.Group>
                    )}
                    {files.length > 0 && (
                      <Command.Group heading="Files" className={groupCls} forceMount>
                        {files.map((f) => (
                          <Command.Item key={f.path} value={`file ${f.path} ${dq}`} className={itemCls} onSelect={() => go(withRepo("/explorer", repoId, { path: f.path }))}>
                            <FileCode2 className="size-4" /> <span className="truncate font-mono text-xs">{f.path}</span>
                          </Command.Item>
                        ))}
                      </Command.Group>
                    )}
                    {!!syms.data?.items.length && (
                      <Command.Group heading="Symbols" className={groupCls} forceMount>
                        {syms.data.items.map((s) => (
                          <Command.Item key={s.id} value={`symbol ${s.qualified_name} ${dq}`} className={itemCls}
                            onSelect={() => go(withRepo("/explorer", repoId, { path: s.file_path, start: s.start_line, end: s.end_line }))}>
                            <Hash className="size-4" /> <span className="truncate">{s.name}</span>
                            <span className="ml-auto shrink-0 font-mono text-2xs text-muted">{s.symbol_type} · {s.file_path}:{s.start_line}</span>
                          </Command.Item>
                        ))}
                      </Command.Group>
                    )}
                  </Command.List>
                </Command>
              </motion.div>
            </D.Content>
          </D.Portal>
        )}
      </AnimatePresence>
    </D.Root>
  );
}
