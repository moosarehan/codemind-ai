"use client";
import { useSyncExternalStore } from "react";
import { useUiStore, type SceneQuality } from "@/stores/ui-store";

export interface QualityProfile {
  dpr: [number, number];
  stars: number;
  nodes: number;
  streamParticles: number;
  postprocessing: boolean;
  antialias: boolean;
}

export const QUALITY: Record<Exclude<SceneQuality, "auto">, QualityProfile> = {
  low: { dpr: [1, 1], stars: 250, nodes: 28, streamParticles: 40, postprocessing: false, antialias: false },
  medium: { dpr: [1, 1.5], stars: 700, nodes: 44, streamParticles: 90, postprocessing: true, antialias: true },
  high: { dpr: [1, 2], stars: 1400, nodes: 64, streamParticles: 160, postprocessing: true, antialias: true },
};

export function detectWebGL(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const c = document.createElement("canvas");
    const gl = (c.getContext("webgl2") || c.getContext("webgl")) as WebGLRenderingContext | null;
    const ok = !!gl;
    (gl?.getExtension("WEBGL_lose_context") as { loseContext?: () => void } | null)?.loseContext?.();
    return ok;
  } catch {
    return false;
  }
}

/** Heuristic starting quality for "auto": small screens / few cores / save-data get a lighter scene. */
export function autoQuality(): Exclude<SceneQuality, "auto"> {
  if (typeof navigator === "undefined") return "medium";
  const nav = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean } };
  if (nav.connection?.saveData) return "low";
  const cores = nav.hardwareConcurrency ?? 4;
  const mem = nav.deviceMemory ?? 8;
  if (window.innerWidth < 768 || cores <= 4 || mem <= 4) return "low";
  if (cores >= 8 && mem >= 8 && window.innerWidth >= 1280) return "high";
  return "medium";
}

const noopSubscribe = () => () => {};
function subscribeResize(cb: () => void) {
  window.addEventListener("resize", cb);
  return () => window.removeEventListener("resize", cb);
}
let webglCache: boolean | undefined;
const cachedWebGL = () => (webglCache ??= detectWebGL());

const REDUCED_QUERY = "(prefers-reduced-motion: reduce)";
function subscribeReduced(cb: () => void) {
  const mq = window.matchMedia(REDUCED_QUERY);
  mq.addEventListener("change", cb);
  return () => mq.removeEventListener("change", cb);
}
export function usePrefersReducedMotion() {
  return useSyncExternalStore(subscribeReduced, () => window.matchMedia(REDUCED_QUERY).matches, () => false);
}

/** Combines OS preference, the in-app motion setting, WebGL availability and the quality setting. */
export function useSceneSupport() {
  const osReduced = usePrefersReducedMotion();
  const motionPref = useUiStore((s) => s.motion);
  const qualityPref = useUiStore((s) => s.sceneQuality);
  // Client-only capability probes, read without a setState-in-effect round trip; null/"medium" during SSR.
  const webgl = useSyncExternalStore(noopSubscribe, cachedWebGL, () => null);
  const auto = useSyncExternalStore(noopSubscribe, autoQuality, () => "medium" as const);
  const reduced = motionPref === "reduced" || (motionPref === "system" && osReduced);
  // Small screens get the static rendering unless the user explicitly picked a 3D quality in Settings.
  const smallScreen = useSyncExternalStore(subscribeResize, () => window.innerWidth < 768, () => false);
  const skip3d = qualityPref === "auto" && smallScreen;
  const quality = qualityPref === "auto" ? auto : qualityPref;
  return { ready: webgl !== null, webgl: !!webgl, reduced, quality, profile: QUALITY[quality], skip3d };
}
