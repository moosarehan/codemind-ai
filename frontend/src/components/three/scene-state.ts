"use client";
import { createContext, useContext } from "react";
import { Vector2 } from "three";

/** Mutable per-frame state shared by the scene modules (kept in a ref, never in React state). */
export interface SceneState {
  pointer: Vector2; // normalized -1..1, smoothed
  rawPointer: Vector2;
  pointerActive: boolean;
  story: "idle" | "selfrag";
  phase: number; // 0..4 in the Self-RAG concept loop
  phaseT: number; // 0..1 progress inside the phase
  reduced: boolean;
  energy: number; // 0..1 pulse used by core + rings
}

export const newSceneState = (story: SceneState["story"], reduced: boolean): SceneState => ({
  pointer: new Vector2(), rawPointer: new Vector2(), pointerActive: false, story, phase: 0, phaseT: 0, reduced, energy: 0,
});

export const SceneStateContext = createContext<{ current: SceneState } | null>(null);
export function useSceneState() {
  const ctx = useContext(SceneStateContext);
  if (!ctx) throw new Error("SceneStateContext missing");
  return ctx;
}

/** Conceptual Self-RAG loop (decorative; not driven by backend computation). */
export const STORY_PHASES = [
  { key: "gather", label: "Code fragments move toward the core", seconds: 3 },
  { key: "decide", label: "RETRIEVE — the core decides whether evidence is needed", seconds: 2.4 },
  { key: "grade", label: "ISREL — relevant fragments light up, irrelevant ones fade", seconds: 3 },
  { key: "verify", label: "ISSUP — verified evidence converges", seconds: 3 },
  { key: "emerge", label: "ISUSE — an organized, grounded answer emerges", seconds: 3 },
] as const;
export const STORY_LENGTH = STORY_PHASES.reduce((s, p) => s + p.seconds, 0);

export function storyAt(t: number) {
  let x = t % STORY_LENGTH;
  for (let i = 0; i < STORY_PHASES.length; i++) {
    const d = STORY_PHASES[i].seconds;
    if (x < d) return { phase: i, phaseT: x / d };
    x -= d;
  }
  return { phase: 0, phaseT: 0 };
}

export const COLORS = { violet: "#8b5cf6", cyan: "#22d3ee", indigo: "#6366f1", lilac: "#c4b5fd", dim: "#334155" };
