"use client";
import { useEffect, useMemo, useRef, type ReactNode } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { EffectComposer, Bloom, Vignette } from "@react-three/postprocessing";
import { Group, MathUtils, Vector3 } from "three";
import { DataStreams } from "./DataStreams";
import { IntelligenceCore, ReflectionRings } from "./IntelligenceCore";
import { NeuralNetwork, StarField } from "./NeuralParticles";
import { OrbitingSymbols, RepositoryFragments } from "./OrbitingSymbols";
import { SceneLighting } from "./SceneLighting";
import { SpatialGrid } from "./SpatialGrid";
import { newSceneState, SceneStateContext, storyAt, useSceneState as useContextState, type SceneState } from "./scene-state";
import type { QualityProfile } from "./support";

/** Drives shared state: smoothed pointer parallax, story phase, core energy, subtle camera drift. */
function Director({ onPhase }: { onPhase?: (p: number) => void }) {
  const { camera, pointer } = useThree();
  const last = useRef(-1);
  const base = useMemo(() => new Vector3().copy(camera.position), [camera]);
  const state = useContextState();
  useFrame((s, dt) => {
    const st = state.current;
    st.rawPointer.set(pointer.x, pointer.y);
    st.pointerActive = Math.abs(pointer.x) < 1 && Math.abs(pointer.y) < 1 && (pointer.x !== 0 || pointer.y !== 0);
    st.pointer.lerp(st.rawPointer, 1 - Math.pow(0.001, dt));
    if (st.story === "selfrag" && !st.reduced) {
      const { phase, phaseT } = storyAt(s.clock.elapsedTime);
      st.phase = phase;
      st.phaseT = phaseT;
      if (phase !== last.current) {
        last.current = phase;
        onPhase?.(phase);
      }
      st.energy = phase === 1 ? Math.sin(phaseT * Math.PI) : phase === 4 ? 0.5 * (1 - phaseT) : 0.1;
    } else {
      st.energy = st.reduced ? 0.2 : 0.15 + Math.sin(s.clock.elapsedTime * 0.8) * 0.08;
    }
    if (!st.reduced) {
      const k = 1 - Math.pow(0.02, dt);
      camera.position.x = MathUtils.lerp(camera.position.x, base.x + st.pointer.x * 0.7, k);
      camera.position.y = MathUtils.lerp(camera.position.y, base.y + st.pointer.y * 0.45, k);
      camera.lookAt(0, 0, 0);
    }
  });
  return null;
}

/** Pointer-reactive tilt of the whole assembly. */
function Parallax({ children }: { children: ReactNode }) {
  const g = useRef<Group>(null);
  const state = useContextState();
  useFrame(() => {
    const st = state.current;
    if (!g.current || st.reduced) return;
    g.current.rotation.x = MathUtils.lerp(g.current.rotation.x, -st.pointer.y * 0.18, 0.06);
    g.current.rotation.y = MathUtils.lerp(g.current.rotation.y, st.pointer.x * 0.25, 0.06);
  });
  return <group ref={g}>{children}</group>;
}

export function NeuralCoreScene({ profile, story, reduced, onPhase, showGrid = true }:
  { profile: QualityProfile; story: "idle" | "selfrag"; reduced: boolean; onPhase?: (p: number) => void; showGrid?: boolean }) {
  const stateRef = useRef<SceneState>(newSceneState(story, reduced));
  useEffect(() => {
    stateRef.current.story = story;
    stateRef.current.reduced = reduced;
  }, [story, reduced]);
  return (
    <SceneStateContext.Provider value={stateRef}>
      <Director onPhase={onPhase} />
      <SceneLighting />
      <StarField count={profile.stars} />
      {showGrid && <SpatialGrid />}
      <Parallax>
        <IntelligenceCore />
        <ReflectionRings />
        <NeuralNetwork count={profile.nodes} />
        <DataStreams particles={profile.streamParticles} />
        <RepositoryFragments />
        <OrbitingSymbols />
      </Parallax>
      {profile.postprocessing && (
        <EffectComposer multisampling={0}>
          <Bloom intensity={0.55} luminanceThreshold={0.7} luminanceSmoothing={0.2} mipmapBlur />
          <Vignette eskil={false} offset={0.2} darkness={0.75} />
        </EffectComposer>
      )}
    </SceneStateContext.Provider>
  );
}
