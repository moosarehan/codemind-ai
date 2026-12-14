"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquare, Pencil, Plus, Search, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ConfirmDialog, Dialog } from "@/components/ui/overlays";
import { Input, Label, Skeleton } from "@/components/ui/primitives";
import { withRepo } from "@/hooks/use-repo-context";
import { errorMessage } from "@/lib/api/client";
import { endpoints, qk } from "@/lib/api/endpoints";
import { cn, relTime } from "@/lib/utils";
import type { Conversation } from "@/types/api";

/** All of the user's conversations, grouped by repository; the current repository is listed first. */
export function ConversationList({ repoId, threadId, onNew, canCreate, onNavigate }:
  { repoId: string; threadId: string | null; onNew: () => void; canCreate: boolean; onNavigate?: () => void }) {
  const qc = useQueryClient();
  const router = useRouter();
  const convs = useQuery({ queryKey: qk.conversations(), queryFn: () => endpoints.conversations() });
  const [q, setQ] = useState("");
  const [renaming, setRenaming] = useState<Conversation | null>(null);
  const [title, setTitle] = useState("");
  const [deleting, setDeleting] = useState<Conversation | null>(null);

  const groups = useMemo(() => {
    const items = (convs.data?.items ?? []).filter((c) => !q || c.title.toLowerCase().includes(q.toLowerCase()));
    const map = new Map<string, { name: string; items: Conversation[] }>();
    for (const c of items) {
      const g = map.get(c.repository_id) ?? { name: c.repository_name ?? "Repository", items: [] };
      g.items.push(c);
      map.set(c.repository_id, g);
    }
    return [...map.entries()].sort(([a], [b]) => Number(b === repoId) - Number(a === repoId));
  }, [convs.data, q, repoId]);

  return (
    <div className="flex h-full flex-col">
      <div className="space-y-2 border-b border-border p-3">
        <Button variant="primary" size="sm" className="w-full" onClick={onNew} disabled={!canCreate}><Plus className="size-3.5" /> New chat</Button>
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
          <Input aria-label="Search conversations" placeholder="Search conversations…" className="h-8 pl-8 text-xs" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {convs.isLoading && Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="mb-1.5 h-9" />)}
        {groups.map(([rid, g]) => (
          <section key={rid} className="mb-3" aria-label={`Conversations in ${g.name}`}>
            <h3 className="px-2 pb-1 text-2xs uppercase tracking-wider text-muted">{g.name}</h3>
            <ul className="space-y-0.5">
              {g.items.map((c) => (
                <li key={c.thread_id} className={cn("group flex items-center rounded-lg pr-1", c.thread_id === threadId ? "bg-violet/12" : "hover:bg-surface-2")}>
                  <Link href={withRepo("/chat", c.repository_id, { thread: c.thread_id })} onClick={onNavigate} aria-current={c.thread_id === threadId ? "page" : undefined}
                    className="flex min-w-0 flex-1 items-center gap-2 px-2 py-1.5">
                    <MessageSquare className={cn("size-3.5 shrink-0", c.thread_id === threadId ? "text-violet-text" : "text-muted")} aria-hidden />
                    <span className="min-w-0">
                      <span className="block truncate text-xs text-fg">{c.title}</span>
                      <span className="block text-[10px] text-muted">{relTime(c.updated_at)} · {c.message_count} msgs{c.busy ? " · running" : ""}</span>
                    </span>
                  </Link>
                  <button aria-label={`Rename ${c.title}`} onClick={() => { setRenaming(c); setTitle(c.title); }} className="grid size-6 place-items-center rounded text-muted opacity-0 hover:text-fg focus:opacity-100 group-hover:opacity-100"><Pencil className="size-3" /></button>
                  <button aria-label={`Delete ${c.title}`} onClick={() => setDeleting(c)} className="grid size-6 place-items-center rounded text-muted opacity-0 hover:text-danger-text focus:opacity-100 group-hover:opacity-100"><Trash2 className="size-3" /></button>
                </li>
              ))}
            </ul>
          </section>
        ))}
        {convs.data && !groups.length && <p className="px-2 py-6 text-center text-xs text-muted">{q ? "No matches." : "No conversations yet."}</p>}
      </div>

      <Dialog open={!!renaming} onOpenChange={(o) => !o && setRenaming(null)} title="Rename conversation">
        <form onSubmit={async (e) => {
          e.preventDefault();
          if (!renaming) return;
          try {
            await endpoints.updateConversation(renaming.thread_id, { title: title.trim() });
            await qc.invalidateQueries({ queryKey: ["conversations"] });
            setRenaming(null);
          } catch (err) { toast.error(errorMessage(err)); }
        }}>
          <Label htmlFor="conv-title">Title</Label>
          <Input id="conv-title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} autoFocus required />
          <div className="mt-4 flex justify-end"><Button type="submit" variant="primary" disabled={!title.trim()}>Save</Button></div>
        </form>
      </Dialog>
      <ConfirmDialog open={!!deleting} onOpenChange={(o) => !o && setDeleting(null)} title="Delete conversation?"
        description={`“${deleting?.title}” and its saved LangGraph state will be permanently deleted.`}
        onConfirm={async () => {
          if (!deleting) return;
          await endpoints.deleteConversation(deleting.thread_id);
          await qc.invalidateQueries({ queryKey: ["conversations"] });
          qc.removeQueries({ queryKey: qk.messages(deleting.thread_id) });
          if (deleting.thread_id === threadId) router.push(withRepo("/chat", repoId));
          toast.success("Conversation deleted");
        }} />
    </div>
  );
}
