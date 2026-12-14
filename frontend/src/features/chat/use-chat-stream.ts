"use client";
import { useCallback, useRef, useState } from "react";
import { ApiError, newRequestId } from "@/lib/api/client";
import { streamSse } from "@/lib/streaming/sse";
import type { ChatFinal, ReflectionEvent } from "@/types/api";

export interface LiveNode {
  key: string;
  node: string;
  running: boolean;
  event?: ReflectionEvent;
  startedAt: number;
}

/**
 * POST /api/chat/stream (via the BFF). The backend streams workflow events (node_start/node_end) and delivers the
 * validated answer only in the final `final` event, after the grounding and usefulness checks; drafts are never sent.
 */
export function useChatStream() {
  const [nodes, setNodes] = useState<LiveNode[]>([]);
  const [pending, setPending] = useState<{ question: string; requestId: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [final, setFinal] = useState<ChatFinal | null>(null);
  const [thread, setThread] = useState<string | null>(null);
  // Live draft answer tokens streamed from the generation nodes. Unverified until the `final` event arrives.
  const [draft, setDraft] = useState<{ node: string; attempt: number; text: string } | null>(null);
  const ctrl = useRef<AbortController | null>(null);
  const seen = useRef(new Set<string>());

  const send = useCallback(async (threadId: string, question: string) => {
    if (ctrl.current) return null;
    const requestId = newRequestId();
    const c = new AbortController();
    ctrl.current = c;
    seen.current = new Set();
    setNodes([]);
    setError(null);
    setFinal(null);
    setPending({ question, requestId });
    setThread(threadId);
    setDraft(null);
    let result: ChatFinal | null = null;
    let counter = 0;
    try {
      await streamSse("/api/chat/stream", { method: "POST", json: { thread_id: threadId, message: question }, headers: { "X-Request-Id": requestId } }, (e) => {
        if (e.event === "node_start") {
          const key = `${e.data.node}#${counter++}`;
          setNodes((n) => [...n, { key, node: e.data.node, running: true, startedAt: performance.now() }]);
        } else if (e.event === "node_end") {
          const ev = e.data.event as ReflectionEvent | undefined;
          const sig = `${e.data.node}:${ev?.duration_ms ?? ""}:${ev?.summary ?? ""}`;
          if (seen.current.has(sig)) return; // duplicate-event guard
          seen.current.add(sig);
          setNodes((list) => {
            const copy = [...list];
            const i = copy.map((x) => x.node).lastIndexOf(e.data.node);
            if (i >= 0) copy[i] = { ...copy[i], running: false, event: ev };
            else copy.push({ key: `${e.data.node}#${counter++}`, node: e.data.node, running: false, event: ev, startedAt: performance.now() });
            return copy;
          });
        } else if (e.event === "draft_start") {
          // A new generation attempt (first draft, regeneration or insufficient-evidence reply) replaces the old draft.
          setDraft({ node: e.data.node, attempt: e.data.attempt ?? 1, text: "" });
        } else if (e.event === "token") {
          const piece = String(e.data.text ?? "");
          setDraft((d) => (d ? { ...d, text: d.text + piece } : { node: e.data.node, attempt: 1, text: piece }));
        } else if (e.event === "final") {
          result = e.data as ChatFinal;
          setFinal(result);
        } else if (e.event === "error") {
          setError(e.data?.message ?? "The workflow failed.");
        }
      }, { signal: c.signal, idleTimeoutMs: 180_000 });
    } catch (e) {
      if (c.signal.aborted) setError("Stopped. The run was cancelled and no unverified answer is shown.");
      else if (e instanceof DOMException && e.name === "TimeoutError") setError("The connection stalled. Your message may still finish on the server; reload the conversation in a moment.");
      else if (e instanceof ApiError && e.status === 409) setError("Another question is still running in this conversation.");
      else setError(e instanceof Error ? e.message : "The request failed.");
    } finally {
      ctrl.current = null;
      setPending(null);
      setDraft(null);
      setNodes((n) => n.map((x) => ({ ...x, running: false })));
    }
    return result;
  }, []);

  const stop = useCallback(() => ctrl.current?.abort(new DOMException("Stopped by user", "AbortError")), []);
  const reset = useCallback(() => { setNodes([]); setError(null); setFinal(null); setDraft(null); }, []);

  return { send, stop, reset, nodes, pending, error, final, thread, draft, busy: !!pending };
}
