"use client";
import { CSRF_HEADER } from "@/lib/auth/constants";

/**
 * Browser API client. All calls go to this Next.js server (same origin) under /api/*; the BFF attaches the
 * session from the HttpOnly cookie. No tokens are ever stored in localStorage or sessionStorage.
 */

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: unknown, public requestId?: string) {
    super(message);
    this.name = "ApiError";
  }
}

type Listener = () => void;
const unauthorizedListeners = new Set<Listener>();
let loggingOut = false;
/** During an intentional logout, 401s from in-flight requests are expected and must not look like an expired session. */
export function setLoggingOut(v: boolean) {
  loggingOut = v;
}
export function onUnauthorized(fn: Listener) {
  unauthorizedListeners.add(fn);
  return () => {
    unauthorizedListeners.delete(fn);
  };
}

export function newRequestId() {
  return typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;
}

export async function parseError(res: Response): Promise<ApiError> {
  let body: any = null;
  try {
    body = await res.json();
  } catch {
    /* non-JSON error body */
  }
  const err = body?.error;
  const detail = typeof body?.detail === "string" ? body.detail : undefined;
  return new ApiError(res.status, err?.code ?? "error", err?.message ?? detail ?? (res.statusText || `HTTP ${res.status}`),
    err?.details, res.headers.get("x-request-id") ?? undefined);
}

export interface ApiInit extends Omit<RequestInit, "body"> {
  json?: unknown;
  body?: BodyInit | null;
  timeoutMs?: number;
}

const SAFE = new Set(["GET", "HEAD"]);

export function buildHeaders(init: ApiInit, accept = "application/json") {
  const headers = new Headers(init.headers);
  headers.set("Accept", accept);
  headers.set("X-Request-Id", newRequestId());
  if (!SAFE.has((init.method ?? "GET").toUpperCase())) headers.set(CSRF_HEADER, "1");
  if (init.json !== undefined) headers.set("Content-Type", "application/json");
  return headers;
}

/** JSON request with timeout and cancellation. GETs retry once on network failure; mutations never auto-retry. */
export async function api<T = unknown>(path: string, init: ApiInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const attempts = SAFE.has(method) ? 2 : 1;
  let lastErr: unknown;
  for (let i = 0; i < attempts; i++) {
    const ctrl = new AbortController();
    const timeout = setTimeout(() => ctrl.abort(new DOMException("Request timed out", "TimeoutError")), init.timeoutMs ?? 60_000);
    const onAbort = () => ctrl.abort(init.signal?.reason);
    init.signal?.addEventListener("abort", onAbort);
    try {
      const res = await fetch(path, {
        ...init,
        method,
        headers: buildHeaders(init),
        body: init.json !== undefined ? JSON.stringify(init.json) : init.body,
        signal: ctrl.signal,
        credentials: "same-origin",
        cache: "no-store",
      });
      if (res.status === 401 && !loggingOut) unauthorizedListeners.forEach((fn) => fn());
      if (!res.ok) throw await parseError(res);
      if (res.status === 204) return undefined as T;
      return (await res.json()) as T;
    } catch (e) {
      lastErr = e;
      if (e instanceof ApiError || init.signal?.aborted) throw e;
      if (e instanceof DOMException && e.name === "TimeoutError") throw new ApiError(408, "timeout", "The request timed out");
    } finally {
      clearTimeout(timeout);
      init.signal?.removeEventListener("abort", onAbort);
    }
  }
  if (lastErr instanceof DOMException && lastErr.name === "AbortError") throw lastErr;
  throw new ApiError(0, "network", "Network error: the CodeMind server could not be reached");
}

export const errorMessage = (e: unknown) => (e instanceof Error ? e.message : String(e));
