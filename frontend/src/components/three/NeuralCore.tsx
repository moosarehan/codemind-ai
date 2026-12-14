"use client";
import dynamic from "next/dynamic";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { STORY_PHASES } from "./scene-state";
import { SceneFallback } from "./SceneFallback";
import { useSceneSupport } from "./support";

// Three.js, R3F and postprocessing are loaded only on the client and only when a scene is actually shown.
const SceneCanvas = dynamic(() => import("./SceneCanvas").then((m) => m.SceneCanvas), { ssr: false, loading: () => <SceneFallback reason="loading" /> });
const NeuralCoreScene = dynamic(() => import("./NeuralCoreScene").then((m) => m.NeuralCoreScene), { ssr: false });

const LABELS = [
  { text: "Code Intelligence", pos: "left-[6%] top-[18%]" },
  { text: "Adaptive Retrieval", pos: "right-[6%] top-[26%]" },
  { text: "Evidence Verification", pos: "left-[8%] bottom-[22%]" },
  { text: "Self-Reflection", pos: "right-[8%] bottom-[16%]" },
];

/**
 * The CodeMind Neural Core. `story="selfrag"` plays the conceptual Self-RAG loop and shows a caption that says so;
 * it is decorative and never claims to reflect real computation.
 */
export function NeuralCore({ story = "idle", labels = true, caption = false, className, showGrid }:
  { story?: "idle" | "selfrag"; labels?: boolean; caption?: boolean; className?: string; showGrid?: boolean }) {
  const { ready, webgl, reduced, profile, skip3d } = useSceneSupport();
  const [lost, setLost] = useState(false);
  const [phase, setPhase] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  // Start WebGL only once the browser is idle so the 3D bundle and shader compilation stay off the critical
  // rendering path (the static SVG is shown until then).
  const [idle, setIdle] = useState(false);
  useEffect(() => {
    const w = window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number; cancelIdleCallback?: (h: number) => void };
    if (w.requestIdleCallback) {
      const h = w.requestIdleCallback(() => setIdle(true), { timeout: 2500 });
      return () => w.cancelIdleCallback?.(h);
    }
    const t = window.setTimeout(() => setIdle(true), 1200);
    return () => window.clearTimeout(t);
  }, []);
  const use3d = ready && idle && webgl && !lost && !reduced && !skip3d;
  const reason = !webgl ? "no-webgl" : lost ? "context-lost" : reduced ? "reduced-motion" : skip3d ? "small-screen" : undefined;

  return (
    <div ref={root} className={cn("relative h-full w-full overflow-hidden", className)}>
      {use3d ? (
        <SceneCanvas profile={profile} onContextLost={() => setLost(true)} eventSource={root}>
          <NeuralCoreScene profile={profile} story={story} reduced={reduced} onPhase={setPhase} showGrid={showGrid} />
        </SceneCanvas>
      ) : (
        <SceneFallback reason={ready ? reason : "loading"} />
      )}
      {labels && (
        <div aria-hidden className="pointer-events-none absolute inset-0 hidden sm:block">
          {LABELS.map((l, i) => (
            <motion.div key={l.text} className={cn("absolute flex items-center gap-2 rounded-full border border-border/80 bg-bg/60 px-3 py-1 font-mono text-[11px] text-fg-2 backdrop-blur", l.pos)}
              initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.6 + i * 0.15, duration: 0.5 }}>
              <span className="size-1.5 rounded-full bg-cyan shadow-[0_0_8px_#22d3ee]" />
              {l.text}
            </motion.div>
          ))}
        </div>
      )}
      {caption && story === "selfrag" && (
        <div className="pointer-events-none absolute inset-x-0 bottom-4 flex justify-center px-4">
          <div className="cm-glass max-w-md rounded-xl border border-border px-4 py-2 text-center">
            <div className="text-2xs uppercase tracking-[0.14em] text-muted">Conceptual animation · not live computation</div>
            <AnimatePresence mode="wait">
              <motion.div key={use3d ? phase : "static"} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }}
                className="mt-0.5 text-xs text-fg" aria-live="off">
                {use3d ? STORY_PHASES[phase].label : "Retrieve → grade relevance → verify grounding → judge usefulness"}
              </motion.div>
            </AnimatePresence>
          </div>
        </div>
      )}
    </div>
  );
}
