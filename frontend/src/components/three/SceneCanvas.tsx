"use client";
import { Canvas, type CanvasProps } from "@react-three/fiber";
import { PerformanceMonitor } from "@react-three/drei";
import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { NoToneMapping } from "three";
import type { QualityProfile } from "./support";

/**
 * Canvas shell shared by every 3D scene:
 * - pauses rendering when off-screen or when the tab is hidden (frameloop "never"),
 * - caps device pixel ratio by quality profile and lowers it when the PerformanceMonitor reports drops,
 * - reports WebGL context loss so the caller can switch to the static fallback,
 * - is aria-hidden and never takes keyboard focus (decorative).
 */
export function SceneCanvas({ profile, children, onContextLost, camera, className, eventSource }:
  { profile: QualityProfile; children: ReactNode; onContextLost: () => void; camera?: CanvasProps["camera"]; className?: string; eventSource?: RefObject<HTMLElement | null> }) {
  const wrap = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(true);
  const [tabVisible, setTabVisible] = useState(true);
  const [dpr, setDpr] = useState(profile.dpr[1]);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => setVisible(e.isIntersecting), { threshold: 0.01 });
    io.observe(el);
    const onVis = () => setTabVisible(document.visibilityState === "visible");
    document.addEventListener("visibilitychange", onVis);
    return () => {
      io.disconnect();
      document.removeEventListener("visibilitychange", onVis);
    };
  }, []);

  return (
    <div ref={wrap} aria-hidden className={className ?? "absolute inset-0"} data-testid="three-scene">
      <Canvas
        frameloop={visible && tabVisible ? "always" : "never"}
        dpr={[profile.dpr[0], Math.min(dpr, profile.dpr[1])]}
        camera={camera ?? { position: [0, 0.6, 8.2], fov: 42, near: 0.1, far: 80 }}
        gl={{ antialias: profile.antialias, alpha: true, powerPreference: "high-performance", toneMapping: NoToneMapping }}
        tabIndex={-1}
        eventSource={eventSource as RefObject<HTMLElement> | undefined}
        eventPrefix="client"
        onCreated={({ gl }) => {
          gl.setClearColor(0x000000, 0);
          const canvas = gl.domElement;
          canvas.addEventListener("webglcontextlost", (e) => {
            e.preventDefault();
            onContextLost();
          }, { once: true });
        }}
      >
        <PerformanceMonitor onDecline={() => setDpr((d) => Math.max(1, d - 0.5))} onIncline={() => setDpr((d) => Math.min(profile.dpr[1], d + 0.25))} />
        {children}
      </Canvas>
    </div>
  );
}
