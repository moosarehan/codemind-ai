"use client";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { cn } from "@/lib/utils";

const TOKENS = [
  {
    id: "RETRIEVE",
    q: "Is outside evidence needed?",
    body: "Decides whether a question needs repository evidence at all. “What is dependency injection?” is answered directly; “Where is dependency injection used in my project?” triggers code retrieval. A deterministic safeguard forces retrieval for repository-specific questions even if the model is confident.",
    outputs: ["NO_RETRIEVAL", "RETRIEVE_CODE", "RETRIEVE_GIT_HISTORY", "MULTI_SOURCE_RETRIEVAL"],
  },
  {
    id: "ISREL",
    q: "Is this evidence relevant?",
    body: "Grades every retrieved chunk against the question in batches. Irrelevant chunks are rejected before generation, partially relevant ones are kept only when they contribute to a multi-source answer.",
    outputs: ["RELEVANT", "PARTIALLY_RELEVANT", "IRRELEVANT"],
  },
  {
    id: "ISSUP",
    q: "Is the answer supported?",
    body: "Splits the draft answer into factual claims and checks each against its cited evidence, plus a deterministic check that every citation points at a real evidence record. Unsupported answers are regenerated or sent back to retrieval.",
    outputs: ["FULLY_SUPPORTED", "PARTIALLY_SUPPORTED", "UNSUPPORTED"],
  },
  {
    id: "ISUSE",
    q: "Is the answer useful?",
    body: "Scores the grounded answer 1–5 against the original request with structured feedback. Below the threshold (4) the answer is revised, within a bounded retry budget. This is an LLM judgment, not measured accuracy.",
    outputs: ["1", "2", "3", "4", "5"],
  },
];

function Diagram({ id }: { id: string }) {
  // Small animated SVG per mechanism; purely explanatory.
  const common = { initial: { pathLength: 0 }, animate: { pathLength: 1 }, transition: { duration: 0.9 } };
  return (
    <svg viewBox="0 0 280 120" className="h-28 w-full" aria-hidden>
      {id === "RETRIEVE" && (
        <>
          <circle cx="40" cy="60" r="14" fill="#8b5cf6" opacity="0.8" />
          <motion.path d="M54 60 C 110 60, 120 25, 190 25" stroke="#22d3ee" strokeWidth="2" fill="none" {...common} />
          <motion.path d="M54 60 C 110 60, 120 95, 190 95" stroke="#6366f1" strokeWidth="2" fill="none" strokeDasharray="4 4" {...common} />
          <rect x="190" y="12" width="78" height="26" rx="7" fill="#22d3ee22" stroke="#22d3ee" />
          <text x="229" y="29" textAnchor="middle" fontSize="10" fill="#67e8f9">retrieve</text>
          <rect x="190" y="82" width="78" height="26" rx="7" fill="#6366f122" stroke="#6366f1" />
          <text x="229" y="99" textAnchor="middle" fontSize="10" fill="#a5b4fc">answer directly</text>
        </>
      )}
      {id === "ISREL" && Array.from({ length: 8 }).map((_, i) => (
        <motion.rect key={i} x={14 + i * 33} y={40} width="26" height="40" rx="5"
          initial={{ opacity: 0.9 }} animate={{ opacity: i % 3 === 0 ? 1 : 0.18, y: i % 3 === 0 ? 30 : 46 }}
          transition={{ delay: 0.15 * i, duration: 0.5 }} fill={i % 3 === 0 ? "#22d3ee" : "#475569"} />
      ))}
      {id === "ISSUP" && (
        <>
          {[0, 1, 2].map((i) => (
            <g key={i}>
              <rect x="14" y={14 + i * 34} width="150" height="24" rx="6" fill="#121827" stroke="#252e40" />
              <text x="24" y={30 + i * 34} fontSize="10" fill="#a0aec0">claim {i + 1}</text>
              <motion.path d={`M168 ${26 + i * 34} L 210 ${26 + i * 34}`} stroke={i === 2 ? "#f43f5e" : "#22c55e"} strokeWidth="2" {...common} transition={{ delay: 0.3 * i, duration: 0.5 }} />
              <motion.text x="222" y={30 + i * 34} fontSize="11" fill={i === 2 ? "#fb7185" : "#4ade80"} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.4 + 0.3 * i }}>
                {i === 2 ? "✗ no evidence" : "✓ cited [" + (i + 1) + "]"}
              </motion.text>
            </g>
          ))}
        </>
      )}
      {id === "ISUSE" && [1, 2, 3, 4, 5].map((n) => (
        <motion.g key={n} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: n * 0.1 }}>
          <rect x={20 + (n - 1) * 50} y={110 - n * 18} width="36" height={n * 18} rx="5" fill={n >= 4 ? "#8b5cf6" : "#334155"} />
          <text x={38 + (n - 1) * 50} y={104 - n * 18} textAnchor="middle" fontSize="10" fill="#a0aec0">{n}</text>
        </motion.g>
      ))}
    </svg>
  );
}

/** Keyboard-accessible tablist explaining the four reflection mechanisms. */
export function ReflectionExplorer() {
  const [active, setActive] = useState(0);
  const t = TOKENS[active];
  return (
    <div className="grid gap-5 md:grid-cols-[220px_1fr]">
      <div role="tablist" aria-label="Self-RAG reflection mechanisms" aria-orientation="vertical" className="flex gap-2 overflow-x-auto md:flex-col"
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowRight") { e.preventDefault(); setActive((a) => (a + 1) % TOKENS.length); }
          if (e.key === "ArrowUp" || e.key === "ArrowLeft") { e.preventDefault(); setActive((a) => (a + TOKENS.length - 1) % TOKENS.length); }
        }}>
        {TOKENS.map((tok, i) => (
          <button key={tok.id} role="tab" id={`tab-${tok.id}`} aria-selected={i === active} aria-controls={`panel-${tok.id}`} tabIndex={i === active ? 0 : -1}
            onClick={() => setActive(i)}
            className={cn("relative shrink-0 rounded-xl border px-4 py-3 text-left transition-colors",
              i === active ? "border-violet/60 bg-violet/10" : "border-border hover:border-border-strong")}>
            <div className="font-mono text-sm font-semibold text-fg">{tok.id}</div>
            <div className="text-xs text-fg-2">{tok.q}</div>
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`panel-${t.id}`} aria-labelledby={`tab-${t.id}`} className="rounded-2xl border border-border bg-surface p-5">
        <AnimatePresence mode="wait">
          <motion.div key={t.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.25 }}>
            <Diagram id={t.id} />
            <p className="mt-3 text-sm leading-relaxed text-fg-2">{t.body}</p>
            <div className="mt-4 flex flex-wrap gap-1.5">
              {t.outputs.map((o) => <span key={o} className="rounded-md border border-border bg-bg-2 px-2 py-0.5 font-mono text-2xs text-fg-2">{o}</span>)}
            </div>
          </motion.div>
        </AnimatePresence>
      </div>
    </div>
  );
}
