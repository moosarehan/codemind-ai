"use client";
import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import { Check, Circle, Loader2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Badge, Progress, statusTone } from "@/components/ui/primitives";
import { errorMessage } from "@/lib/api/client";
import { endpoints } from "@/lib/api/endpoints";
import { streamSse } from "@/lib/streaming/sse";
import { cn, titleCase } from "@/lib/utils";
import type { Job } from "@/types/api";

/**
 * The ten user-facing indexing steps mapped onto the worker's real stage names
 * (backend/app/ingestion/indexer.py). Several steps are reported by one backend stage; that is shown honestly.
 */
const STEPS: { label: string; stages: string[]; note?: string }[] = [
  { label: "Repository imported", stages: ["preparing", "claimed"] },
  { label: "Files discovered", stages: ["scanning"] },
  { label: "Files classified", stages: ["scanning"], note: "reported with discovery" },
  { label: "Source code parsed", stages: ["parsing"] },
  { label: "Documents loaded", stages: ["parsing"], note: "PDF/DOCX via Docling, reported with parsing" },
  { label: "Dependency relationships extracted", stages: ["git_history", "issues", "dependencies"], note: "includes Git history and issues" },
  { label: "Chunks generated", stages: ["chunks"] },
  { label: "NVIDIA embeddings generated", stages: ["embedding"] },
  { label: "Qdrant vectors indexed", stages: ["embedding"], note: "upserted per embedding batch" },
  { label: "Snapshot verified and published", stages: ["verifying", "published"] },
];
const ORDER = ["claimed", "preparing", "scanning", "parsing", "git_history", "issues", "dependencies", "chunks", "embedding", "verifying", "published"];

interface Live {
  status: string;
  stage: string | null;
  progress: number;
  message: string | null;
  error?: string | null;
}

export function IndexingPipeline({ jobId, onDone, compact }: { jobId: string; onDone?: (j: Live) => void; compact?: boolean }) {
  const qc = useQueryClient();
  const [st, setSt] = useState<Live>({ status: "QUEUED", stage: null, progress: 0, message: "Waiting for the indexing worker…" });
  const [log, setLog] = useState<{ stage: string; message: string; level?: string }[]>([]);
  const [conn, setConn] = useState<"live" | "polling" | "closed">("live");
  const [cancelling, setCancelling] = useState(false);
  const doneRef = useRef(false);
  const onDoneRef = useRef(onDone);
  useEffect(() => {
    onDoneRef.current = onDone;
  }, [onDone]);

  useEffect(() => {
    const ctrl = new AbortController();
    let poll: ReturnType<typeof setInterval> | undefined;
    const finish = (j: Live) => {
      if (doneRef.current) return;
      doneRef.current = true;
      setConn("closed");
      qc.invalidateQueries({ queryKey: ["repos"] });
      qc.invalidateQueries({ queryKey: ["repo"] });
      onDoneRef.current?.(j);
    };
    const startPolling = () => {
      setConn("polling");
      poll = setInterval(async () => {
        try {
          const j = await endpoints.job(jobId);
          setSt(j as unknown as Live);
          if (["SUCCEEDED", "FAILED", "CANCELLED"].includes(j.status)) {
            clearInterval(poll);
            finish(j as unknown as Live);
          }
        } catch {
          /* keep polling */
        }
      }, 3000);
    };
    // Backend sends `progress` (new log events), `status` (job snapshot, ~1/s) and `done`.
    streamSse(`/api/jobs/${jobId}/events`, {}, (e) => {
      if (e.event === "progress") setLog((l) => [...l.slice(-60), e.data]);
      if (e.event === "status" || e.event === "done") setSt(e.data);
      if (e.event === "done") finish(e.data);
    }, { signal: ctrl.signal, idleTimeoutMs: 30_000 })
      .then(() => { if (!doneRef.current && !ctrl.signal.aborted) startPolling(); })
      .catch(() => { if (!ctrl.signal.aborted && !doneRef.current) startPolling(); });
    return () => {
      ctrl.abort();
      clearInterval(poll);
    };
  }, [jobId, qc]);

  const stageIdx = ORDER.indexOf(st.stage ?? "");
  const terminal = ["SUCCEEDED", "FAILED", "CANCELLED"].includes(st.status);
  const stepState = (s: (typeof STEPS)[number]) => {
    if (st.status === "SUCCEEDED") return "done";
    const idxs = s.stages.map((x) => ORDER.indexOf(x));
    const max = Math.max(...idxs);
    const min = Math.min(...idxs);
    if (stageIdx > max) return "done";
    if (stageIdx >= min && stageIdx <= max) return terminal ? (st.status === "FAILED" ? "failed" : "stopped") : "active";
    return "todo";
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Badge tone={statusTone(st.status)}>{titleCase(st.status)}</Badge>
          {st.stage && <span className="font-mono text-2xs text-muted">stage: {st.stage}</span>}
        </div>
        <span className="text-2xs text-muted" aria-live="polite">{conn === "live" ? "Live (Server-Sent Events)" : conn === "polling" ? "Stream unavailable — polling" : "Stream closed"}</span>
      </div>
      <div>
        <div className="mb-1 flex justify-between text-xs text-fg-2"><span className="truncate pr-2">{st.message}</span><span className="tabular-nums">{Math.round(st.progress)}%</span></div>
        {/* Percent comes from the worker; it is only shown as determinate once the worker has reported progress. */}
        <Progress value={st.progress} label="Indexing progress" indeterminate={st.status === "QUEUED" || (st.status === "RUNNING" && st.progress <= 1)} />
      </div>
      {st.error && <p className="rounded-lg border border-danger/30 bg-danger/10 px-3 py-2 text-xs text-danger-text">{st.error}</p>}

      {!compact && (
        <ol className="grid gap-1.5 sm:grid-cols-2" aria-label="Indexing pipeline">
          {STEPS.map((s, i) => {
            const state = stepState(s);
            return (
              <motion.li key={s.label} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.03 }}
                className={cn("flex items-center gap-2.5 rounded-lg border px-2.5 py-2 text-xs",
                  state === "active" ? "border-violet/50 bg-violet/10" : state === "done" ? "border-border bg-surface" : state === "failed" ? "border-danger/40 bg-danger/10" : "border-border/60 bg-transparent")}>
                <span className="grid size-5 shrink-0 place-items-center">
                  {state === "done" ? <Check className="size-4 text-success-text" aria-hidden /> : state === "active" ? <Loader2 className="size-4 animate-spin text-violet-text" aria-hidden />
                    : state === "failed" ? <X className="size-4 text-danger-text" aria-hidden /> : <Circle className="size-3 text-muted" aria-hidden />}
                </span>
                <span className="min-w-0">
                  <span className="block text-fg">{i + 1}. {s.label}</span>
                  {s.note && <span className="block text-2xs text-muted">{s.note}</span>}
                </span>
                <span className="sr-only">{state}</span>
              </motion.li>
            );
          })}
        </ol>
      )}

      {!compact && log.length > 0 && (
        <details className="group rounded-lg border border-border bg-bg-2">
          <summary className="cursor-pointer px-3 py-2 text-xs text-fg-2">Worker event log ({log.length})</summary>
          <ol className="max-h-48 overflow-auto px-3 pb-2 font-mono text-2xs text-muted">
            <AnimatePresence initial={false}>
              {log.map((l, i) => (
                <motion.li key={i} initial={{ opacity: 0 }} animate={{ opacity: 1 }} className={l.level === "ERROR" ? "text-danger-text" : l.level === "WARNING" ? "text-warning-text" : ""}>
                  [{l.stage}] {l.message}
                </motion.li>
              ))}
            </AnimatePresence>
          </ol>
        </details>
      )}

      {!terminal && (
        <Button variant="ghost" size="sm" loading={cancelling} className="text-danger-text" onClick={async () => {
          setCancelling(true);
          try {
            await endpoints.cancelJob(jobId);
            toast.message("Cancellation requested. The worker stops at the next safe point.");
          } catch (e) {
            toast.error(errorMessage(e));
          } finally {
            setCancelling(false);
          }
        }}>Cancel indexing</Button>
      )}
    </div>
  );
}

export type { Job };
