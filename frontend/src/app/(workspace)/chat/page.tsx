"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { History, MessagesSquare, PanelRightClose, PanelRightOpen, RotateCcw, Send, Sparkles, Square } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Group as PanelGroup, Panel, Separator as PanelResizeHandle } from "react-resizable-panels";
import { toast } from "sonner";
import { Dialog as D } from "radix-ui";
import { LogoMark } from "@/components/branding/Logo";
import { Button } from "@/components/ui/button";
import { Badge, ErrorNote, Kbd, NativeSelect, Notice, Skeleton } from "@/components/ui/primitives";
import { Markdown } from "@/features/chat/Markdown";
import { ConversationList } from "@/features/chat/ConversationList";
import { EvidencePanel, LiveTrace } from "@/features/chat/EvidencePanel";
import { MessageItem } from "@/features/chat/MessageItem";
import { useChatStream } from "@/features/chat/use-chat-stream";
import { RequireRepo } from "@/features/repositories/RequireRepo";
import { withRepo } from "@/hooks/use-repo-context";
import { errorMessage } from "@/lib/api/client";
import { endpoints, qk } from "@/lib/api/endpoints";
import { cn, shortSha } from "@/lib/utils";
import { useUiStore } from "@/stores/ui-store";
import type { Repository } from "@/types/api";

const SUGGESTIONS = [
  "Explain the complete architecture.",
  "Where is authentication implemented?",
  "Which functions communicate with the database?",
  "Why was this function changed?",
  "Which tests cover this module?",
  "What would be affected if I changed this API?",
];

function ChatWorkspace({ repo }: { repo: Repository }) {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const qc = useQueryClient();
  const threadId = params.get("thread");
  const evidenceOpen = useUiStore((s) => s.evidencePanelOpen);
  const setUi = useUiStore((s) => s.set);
  const [input, setInput] = useState(params.get("q") ?? "");
  // Selection is remembered per thread, so switching threads needs no reset effect.
  const [selection, setSelection] = useState<{ thread: string | null; id: string } | null>(null);
  const selectedMsg = selection && selection.thread === threadId ? selection.id : null;
  const setSelectedMsg = (id: string) => setSelection({ thread: threadId, id });
  const [freshId, setFreshId] = useState<string | null>(null);
  const [mobileConvs, setMobileConvs] = useState(false);
  const [mobileEvidence, setMobileEvidence] = useState(false);
  const stream = useChatStream();
  const bottom = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const convs = useQuery({ queryKey: qk.conversations(), queryFn: () => endpoints.conversations() });
  const conv = convs.data?.items.find((c) => c.thread_id === threadId);
  const snaps = useQuery({ queryKey: qk.snapshots(repo.id), queryFn: () => endpoints.snapshots(repo.id) });
  const messages = useQuery({ queryKey: qk.messages(threadId ?? ""), queryFn: () => endpoints.messages(threadId!), enabled: !!threadId });
  const list = useMemo(() => messages.data ?? [], [messages.data]);
  const lastAssistant = [...list].reverse().find((m) => m.role === "assistant") ?? null;
  const inspected = list.find((m) => m.id === selectedMsg) ?? lastAssistant;
  const lastUser = [...list].reverse().find((m) => m.role === "user");

  const isPending = !!stream.pending;
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [list.length, stream.nodes.length, isPending]);
  // Stream output (trace, error) is shown only in the thread that started it.
  const streamError = stream.thread === threadId ? stream.error : null;

  async function ensureThread(): Promise<string | null> {
    if (threadId) return threadId;
    try {
      const c = await endpoints.createConversation(repo.id);
      await qc.invalidateQueries({ queryKey: ["conversations"] });
      router.replace(withRepo("/chat", repo.id, { thread: c.thread_id }));
      return c.thread_id;
    } catch (e) {
      toast.error(errorMessage(e));
      return null;
    }
  }

  async function send(text: string) {
    const q = text.trim();
    if (!q || stream.busy) return;
    const tid = await ensureThread();
    if (!tid) return;
    setInput("");
    if (params.get("q")) { const n = new URLSearchParams(params); n.delete("q"); n.set("thread", tid); router.replace(`${pathname}?${n}`); }
    const result = await stream.send(tid, q);
    await qc.invalidateQueries({ queryKey: qk.messages(tid) });
    qc.invalidateQueries({ queryKey: ["conversations"] });
    if (result) {
      const fresh = (qc.getQueryData(qk.messages(tid)) as typeof list | undefined)?.filter((m) => m.role === "assistant").pop();
      if (fresh) { setFreshId(fresh.id); setSelectedMsg(fresh.id); }
    }
    inputRef.current?.focus();
  }

  async function switchSnapshot(id: string) {
    if (!threadId) return;
    try {
      await endpoints.updateConversation(threadId, { snapshot_id: id });
      await qc.invalidateQueries({ queryKey: ["conversations"] });
      await qc.invalidateQueries({ queryKey: qk.messages(threadId) });
      toast.success("Conversation moved to the selected snapshot");
    } catch (e) { toast.error(errorMessage(e)); }
  }

  const ready = repo.active_snapshot?.status === "READY";
  const center = (
    <div className="flex h-full min-w-0 flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-2 text-xs">
        <Button variant="ghost" size="icon-sm" className="lg:hidden" aria-label="Show conversations" onClick={() => setMobileConvs(true)}><MessagesSquare className="size-4" /></Button>
        <h2 className="min-w-0 truncate text-sm font-medium text-fg">{conv?.title ?? "New conversation"}</h2>
        <span className="text-muted">· {repo.name}</span>
        {conv && (
          <label className="ml-auto flex items-center gap-1.5 text-muted">
            <History className="size-3.5" aria-hidden /><span className="hidden sm:inline">Snapshot</span>
            <NativeSelect aria-label="Conversation snapshot" className="h-7 w-auto py-0 text-xs" value={conv.snapshot_id ?? ""} onChange={(e) => switchSnapshot(e.target.value)} disabled={stream.busy}>
              {snaps.data?.filter((s) => s.status === "READY").map((s) => <option key={s.id} value={s.id}>{s.commit_sha ? shortSha(s.commit_sha, 8) : s.id.slice(0, 8)}{s.active ? " (latest)" : ""}</option>)}
            </NativeSelect>
          </label>
        )}
        <Button variant="ghost" size="icon-sm" className="hidden xl:inline-flex" aria-label={evidenceOpen ? "Hide evidence panel" : "Show evidence panel"} aria-pressed={evidenceOpen}
          onClick={() => setUi({ evidencePanelOpen: !evidenceOpen })}>{evidenceOpen ? <PanelRightClose className="size-4" /> : <PanelRightOpen className="size-4" />}</Button>
        <Button variant="ghost" size="icon-sm" className="xl:hidden" aria-label="Show evidence" onClick={() => setMobileEvidence(true)}><PanelRightOpen className="size-4" /></Button>
      </div>
      {conv && !conv.is_latest_snapshot && <Notice tone="warning" className="m-3 mb-0">This conversation is pinned to an older snapshot. Answers and citations refer to that version; switch snapshots above to use the latest index.</Notice>}

      <div className="min-h-0 flex-1 overflow-y-auto" aria-live="off">
        <div className="mx-auto max-w-3xl space-y-5 px-3 py-5 sm:px-5">
          {threadId && messages.isLoading && <><Skeleton className="ml-auto h-10 w-2/3" /><Skeleton className="h-32" /></>}
          {messages.error && <ErrorNote>{(messages.error as Error).message}</ErrorNote>}
          {(!threadId || (messages.data && !list.length)) && !stream.pending && (
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="pt-8 text-center">
              <LogoMark size={48} animated className="mx-auto" />
              <h3 className="mt-4 text-lg font-semibold">Ask anything about {repo.name}</h3>
              <p className="mx-auto mt-1 max-w-md text-sm text-fg-2">General questions are answered directly. Repository questions are retrieved, graded, verified and cited.</p>
              <div className="mt-6 grid gap-2 sm:grid-cols-2">
                {SUGGESTIONS.map((s, i) => (
                  <motion.button key={s} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.1 + i * 0.04 }} disabled={!ready}
                    onClick={() => send(s)} className="flex items-center gap-2 rounded-xl border border-border bg-surface px-3 py-2.5 text-left text-sm text-fg-2 transition-colors hover:border-violet/50 hover:text-fg disabled:opacity-50">
                    <Sparkles className="size-3.5 shrink-0 text-violet-text" aria-hidden /> {s}
                  </motion.button>
                ))}
              </div>
            </motion.div>
          )}
          {list.map((m) => (
            <div key={m.id} onClick={() => m.role === "assistant" && setSelectedMsg(m.id)}>
              <MessageItem m={m} repoId={repo.id} animate={m.id === freshId} selected={m.role === "assistant" && inspected?.id === m.id}
                onInspect={m.role === "assistant" ? () => { setSelectedMsg(m.id); setUi({ evidencePanelOpen: true }); if (window.innerWidth < 1280) setMobileEvidence(true); } : undefined} />
            </div>
          ))}
          <AnimatePresence>
            {stream.pending && (
              <motion.div key="pending" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="space-y-4">
                <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-md bg-violet/15 px-4 py-2.5 text-sm"><p className="whitespace-pre-wrap">{stream.pending.question}</p></div>
                <div className="flex gap-3">
                  <div className="mt-1 hidden sm:block"><LogoMark size={26} title={null} /></div>
                  <div className="min-w-0 flex-1 space-y-3 rounded-2xl border border-violet/30 bg-surface px-4 py-3">
                    {stream.draft && stream.draft.text && (
                      <section aria-label="Draft answer, not yet verified" className="rounded-xl border border-dashed border-warning/40 bg-warning/5 p-3">
                        <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                          <Badge tone="warning">Draft · not yet verified</Badge>
                          <span className="text-[11px] text-muted">
                            {stream.draft.node === "regenerate" || stream.draft.node === "direct_regeneration" ? `Revised draft (attempt ${stream.draft.attempt})` : stream.draft.node === "insufficient_evidence" ? "Insufficient-evidence reply" : "Streaming from the model"} — grounding and usefulness checks run before it is final.
                          </span>
                        </div>
                        <div className="opacity-90"><Markdown text={stream.draft.text} /></div>
                      </section>
                    )}
                    <LiveTrace nodes={stream.nodes} compact />
                  </div>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
          {streamError && <ErrorNote>{streamError}</ErrorNote>}
          <div ref={bottom} />
        </div>
      </div>

      <form onSubmit={(e: FormEvent) => { e.preventDefault(); void send(input); }} className="border-t border-border bg-bg/80 p-3 backdrop-blur">
        <div className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border border-border bg-input p-2 focus-within:border-violet focus-within:ring-2 focus-within:ring-violet/20">
          <label htmlFor="chat-input" className="sr-only">Message</label>
          <textarea id="chat-input" ref={inputRef} value={input} onChange={(e) => setInput(e.target.value)} maxLength={4000} rows={1} disabled={!ready}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(input); } }}
            placeholder={ready ? "Ask about the repository… (Enter to send, Shift+Enter for a new line)" : "Waiting for indexing…"}
            className="max-h-40 min-h-9 flex-1 resize-none bg-transparent px-2 py-1.5 text-sm text-fg outline-none placeholder:text-muted [field-sizing:content]" />
          {stream.busy ? (
            <Button type="button" variant="danger" size="sm" onClick={stream.stop} aria-label="Stop"><Square className="size-3.5" /> Stop</Button>
          ) : (
            <>
              <Button type="button" variant="ghost" size="icon-sm" className="h-8 w-8" disabled={!lastUser} onClick={() => lastUser && send(lastUser.content)} aria-label="Retry last question"><RotateCcw className="size-4" /></Button>
              <Button type="submit" variant="primary" size="sm" disabled={!input.trim() || !ready} aria-label="Send"><Send className="size-3.5" /> Send</Button>
            </>
          )}
        </div>
        <p className="mx-auto mt-1.5 max-w-3xl text-center text-[11px] text-muted">Answers come from NVIDIA-hosted models over your indexed snapshot. <Kbd>Ctrl</Kbd> <Kbd>K</Kbd> to search.</p>
      </form>
    </div>
  );

  const evidence = stream.pending
    ? <div className="p-4"><h3 className="mb-3 text-xs font-semibold uppercase tracking-wider text-muted">Live Self-RAG trace</h3><LiveTrace nodes={stream.nodes} /></div>
    : <EvidencePanel repoId={repo.id} message={inspected ?? null} />;
  const conversations = <ConversationList repoId={repo.id} threadId={threadId} onNew={async () => {
    try {
      const c = await endpoints.createConversation(repo.id);
      await qc.invalidateQueries({ queryKey: ["conversations"] });
      router.push(withRepo("/chat", repo.id, { thread: c.thread_id }));
      setMobileConvs(false);
    } catch (e) { toast.error(errorMessage(e)); }
  }} canCreate={ready} onNavigate={() => setMobileConvs(false)} />;

  return (
    <>
      <div className="hidden h-full lg:block">
        <PanelGroup orientation="horizontal" className="h-full">
          <Panel defaultSize="20" minSize="14" maxSize="30" className="border-r border-border bg-bg-2/50">{conversations}</Panel>
          <PanelResizeHandle className="w-1 hover:bg-violet/40" aria-label="Resize conversations" />
          <Panel defaultSize="52" minSize="35">{center}</Panel>
          {evidenceOpen && (
            <>
              <PanelResizeHandle className="hidden w-1 hover:bg-violet/40 xl:block" aria-label="Resize evidence" />
              <Panel defaultSize="28" minSize="20" className="hidden border-l border-border bg-bg-2/50 xl:block">
                <aside aria-label="Evidence and Self-RAG inspection" className="h-full overflow-y-auto">{evidence}</aside>
              </Panel>
            </>
          )}
        </PanelGroup>
      </div>
      <div className="h-full lg:hidden">{center}</div>
      {[{ open: mobileConvs, set: setMobileConvs, title: "Conversations", side: "left", body: conversations },
        { open: mobileEvidence, set: setMobileEvidence, title: "Evidence", side: "right", body: evidence }].map((d) => (
        <D.Root key={d.title} open={d.open} onOpenChange={d.set}>
          <D.Portal>
            <D.Overlay className="fixed inset-0 z-50 bg-black/60" />
            <D.Content className={cn("fixed inset-y-0 z-50 w-[88vw] max-w-sm overflow-y-auto border-border bg-bg-2", d.side === "left" ? "left-0 border-r" : "right-0 border-l")}>
              <D.Title className="border-b border-border px-4 py-3 text-sm font-semibold">{d.title}</D.Title>
              <D.Description className="sr-only">{d.title} panel</D.Description>
              {d.body}
            </D.Content>
          </D.Portal>
        </D.Root>
      ))}
    </>
  );
}

export default function ChatPage() {
  return <Suspense><div className="h-full"><RequireRepo>{(repo) => <ChatWorkspace repo={repo} />}</RequireRepo></div></Suspense>;
}
