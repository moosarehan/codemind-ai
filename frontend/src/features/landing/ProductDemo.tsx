"use client";
import { AnimatePresence, motion, useInView } from "motion/react";
import { Check, FileCode2, GitBranch, Network, Search, ShieldCheck, Sparkles, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge } from "@/components/ui/primitives";
import { cn } from "@/lib/utils";

const STEPS = [
  { icon: Upload, title: "Repository import", detail: "example-app.zip · 41 files" },
  { icon: FileCode2, title: "Source code parsing", detail: "Tree-sitter AST → functions, classes, imports" },
  { icon: Search, title: "Intelligent retrieval", detail: "Dense + BM25 → Reciprocal Rank Fusion" },
  { icon: Network, title: "Evidence selection", detail: "ISREL keeps 4 of 12 candidates" },
  { icon: ShieldCheck, title: "Self-RAG verification", detail: "ISSUP checks every claim against evidence" },
  { icon: Sparkles, title: "Final cited answer", detail: "Answer with [1] [2] source citations" },
];

/** Illustrative walkthrough. The data shown is example data, labelled as such, and not fetched from any backend. */
export function ProductDemo() {
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { margin: "-20% 0px" });
  const [step, setStep] = useState(0);
  useEffect(() => {
    if (!inView) return;
    const t = setInterval(() => setStep((s) => (s + 1) % (STEPS.length + 2)), 1500);
    return () => clearInterval(t);
  }, [inView]);
  const done = Math.min(step, STEPS.length);

  return (
    <div ref={ref} className="grid gap-6 lg:grid-cols-[1fr_1.1fr]">
      <ol className="space-y-2" aria-label="Pipeline stages">
        {STEPS.map((s, i) => {
          const state = i < done ? "done" : i === done ? "active" : "todo";
          return (
            <li key={s.title} className={cn("flex items-center gap-3 rounded-xl border px-3 py-2.5 transition-colors duration-300",
              state === "active" ? "border-violet/60 bg-violet/10" : state === "done" ? "border-border bg-surface" : "border-border/60 bg-transparent")}>
              <span className={cn("grid size-8 place-items-center rounded-lg border", state === "done" ? "border-success/40 text-success-text" : "border-border text-violet-text")}>
                {state === "done" ? <Check className="size-4" aria-hidden /> : <s.icon className="size-4" aria-hidden />}
              </span>
              <div className="min-w-0">
                <div className="text-sm font-medium">{s.title}</div>
                <div className="truncate font-mono text-2xs text-muted">{s.detail}</div>
              </div>
              <span className="sr-only">{state === "done" ? "completed" : state === "active" ? "in progress" : "pending"}</span>
            </li>
          );
        })}
      </ol>
      <div className="cm-glass relative min-h-80 overflow-hidden rounded-2xl border border-border p-5">
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs text-fg-2"><GitBranch className="size-3.5" /> example-app · main</div>
          <Badge tone="warning">Illustrative example data</Badge>
        </div>
        <div className="space-y-3">
          <div className="ml-auto w-fit max-w-[85%] rounded-xl bg-violet/15 px-3 py-2 text-sm">Where is authentication implemented?</div>
          <AnimatePresence mode="wait">
            {done < STEPS.length ? (
              <motion.div key="working" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="rounded-xl border border-border bg-bg-2 p-3 font-mono text-2xs text-fg-2">
                <div className="mb-1 text-violet-text">● {STEPS[done].title}…</div>
                <div className="space-y-1">
                  {STEPS.slice(0, done).map((s) => <div key={s.title} className="text-muted">✓ {s.title}</div>)}
                </div>
              </motion.div>
            ) : (
              <motion.div key="answer" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="rounded-xl border border-border bg-surface p-3 text-sm leading-relaxed">
                Login is handled by <code className="rounded bg-surface-2 px-1 font-mono text-xs">login_user()</code>, which verifies the password hash before issuing a session token
                <span className="mx-1 rounded bg-violet/25 px-1 text-2xs font-semibold text-violet-text">1</span>. Tokens are validated in the request dependency
                <span className="mx-1 rounded bg-violet/25 px-1 text-2xs font-semibold text-violet-text">2</span>.
                <div className="mt-3 space-y-1 border-t border-border pt-2 font-mono text-2xs text-muted">
                  <div>[1] app/services/auth.py · lines 18–42</div>
                  <div>[2] app/api/deps.py · lines 9–27</div>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  <Badge tone="success">ISSUP fully supported</Badge>
                  <Badge tone="violet">ISUSE 5/5</Badge>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </div>
  );
}
