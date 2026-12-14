"use client";
import { buildHeaders, parseError, type ApiInit } from "@/lib/api/client";

export interface SseEvent<T = any> {
  event: string;
  data: T;
  id?: string;
}

/** Parse a text/event-stream chunk buffer; returns parsed events and the unconsumed remainder. */
export function parseSseBuffer(buffer: string): { events: SseEvent[]; rest: string } {
  const events: SseEvent[] = [];
  const normalized = buffer.replace(/\r\n/g, "\n");
  let rest = normalized;
  let idx: number;
  while ((idx = rest.indexOf("\n\n")) >= 0) {
    const raw = rest.slice(0, idx);
    rest = rest.slice(idx + 2);
    let event = "message";
    let id: string | undefined;
    const dataLines: string[] = [];
    for (const line of raw.split("\n")) {
      if (line.startsWith(":")) continue; // comment / keep-alive
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("id:")) id = line.slice(3).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).replace(/^ /, ""));
    }
    if (!dataLines.length) continue;
    const text = dataLines.join("\n");
    let data: unknown = text;
    try {
      data = JSON.parse(text);
    } catch {
      /* plain text payload */
    }
    events.push({ event, data, id });
  }
  return { events, rest };
}

export interface StreamOptions {
  signal?: AbortSignal;
  /** Abort if no bytes arrive for this long (the backends send keep-alives). */
  idleTimeoutMs?: number;
}

/**
 * fetch-based SSE so authenticated POST streams work (EventSource only supports GET without custom headers).
 * Duplicate events (same id) are dropped.
 */
export async function streamSse(path: string, init: ApiInit, onEvent: (e: SseEvent) => void, opts: StreamOptions = {}) {
  const ctrl = new AbortController();
  const forwardAbort = () => ctrl.abort(opts.signal?.reason);
  opts.signal?.addEventListener("abort", forwardAbort);
  let idleTimer: ReturnType<typeof setTimeout> | undefined;
  const idle = opts.idleTimeoutMs ?? 120_000;
  const armIdle = () => {
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => ctrl.abort(new DOMException("Stream stalled", "TimeoutError")), idle);
  };
  const seen = new Set<string>();
  try {
    armIdle();
    const res = await fetch(path, {
      ...init,
      method: init.method ?? "GET",
      headers: buildHeaders(init, "text/event-stream"),
      body: init.json !== undefined ? JSON.stringify(init.json) : init.body,
      signal: ctrl.signal,
      credentials: "same-origin",
      cache: "no-store",
    });
    if (!res.ok || !res.body) throw await parseError(res);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      armIdle();
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseSseBuffer(buffer);
      buffer = parsed.rest;
      for (const ev of parsed.events) {
        if (ev.id) {
          if (seen.has(ev.id)) continue;
          seen.add(ev.id);
        }
        onEvent(ev);
      }
    }
  } finally {
    clearTimeout(idleTimer);
    opts.signal?.removeEventListener("abort", forwardAbort);
  }
}
