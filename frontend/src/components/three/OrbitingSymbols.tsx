"use client";
import { useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import { Float } from "@react-three/drei";
import { AdditiveBlending, Group, Mesh, MeshBasicMaterial, Sprite, SpriteMaterial } from "three";
import { COLORS, useSceneState } from "./scene-state";
import { fragmentTexture, glyphTexture } from "./textures";

const GLYPHS = ["{ }", "</>", "( )", "=>", "fn", "#", "[ ]", "::", "λ", "@"];
const FRAGMENTS = 9;
const ease = (t: number) => 1 - Math.pow(1 - Math.min(Math.max(t, 0), 1), 3);

/** Floating code glyphs (procedural canvas sprites). */
export function OrbitingSymbols() {
  const group = useRef<Group>(null);
  const state = useSceneState();
  const items = useMemo(
    () => GLYPHS.map((g, i) => ({
      g,
      angle: (i / GLYPHS.length) * Math.PI * 2,
      r: 3.9 + (i % 3) * 0.45,
      y: Math.sin(i * 1.7) * 1.4,
      color: i % 2 ? COLORS.cyan : COLORS.lilac,
    })),
    [],
  );
  useFrame((_, dt) => {
    if (group.current && !state.current.reduced) group.current.rotation.y -= dt * 0.05;
  });
  return (
    <group ref={group}>
      {items.map((it, i) => (
        <Float key={i} speed={state.current.reduced ? 0 : 1.2} rotationIntensity={0} floatIntensity={0.6}>
          <sprite position={[Math.cos(it.angle) * it.r, it.y, Math.sin(it.angle) * it.r]} scale={[0.55, 0.55, 0.55]}>
            <spriteMaterial map={glyphTexture(it.g, it.color)} transparent opacity={0.85} depthWrite={false} blending={AdditiveBlending} />
          </sprite>
        </Float>
      ))}
    </group>
  );
}

/**
 * Orbiting repository fragments (abstract file cards). In the "selfrag" story they act out the conceptual loop:
 * move toward the core, relevant ones (every third) light up, the rest fade, verified ones converge.
 */
export function RepositoryFragments() {
  const group = useRef<Group>(null);
  const refs = useRef<(Mesh | null)[]>([]);
  const halos = useRef<(Sprite | null)[]>([]);
  const state = useSceneState();
  const frags = useMemo(
    () => Array.from({ length: FRAGMENTS }, (_, i) => ({
      angle: (i / FRAGMENTS) * Math.PI * 2 + 0.3,
      y: Math.sin(i * 2.1) * 1.1,
      relevant: i % 3 === 0,
      tilt: Math.sin(i * 3.3) * 0.4,
    })),
    [],
  );

  useFrame((s, dt) => {
    const st = state.current;
    if (group.current && !st.reduced) group.current.rotation.y += dt * 0.07;
    frags.forEach((f, i) => {
      const m = refs.current[i];
      const halo = halos.current[i];
      if (!m) return;
      let radius = 4.6;
      let opacity = 0.85;
      let glow = 0;
      if (st.story === "selfrag") {
        const { phase, phaseT } = st;
        if (phase === 0) radius = 4.6 - ease(phaseT) * 1.2;
        else if (phase === 1) radius = 3.4;
        else if (phase === 2) {
          radius = 3.4;
          glow = f.relevant ? ease(phaseT) : 0;
          opacity = f.relevant ? 1 : 0.85 - ease(phaseT) * 0.7;
        } else if (phase === 3) {
          radius = f.relevant ? 3.4 - ease(phaseT) * 1.5 : 3.4 + ease(phaseT) * 1.2;
          glow = f.relevant ? 1 : 0;
          opacity = f.relevant ? 1 : 0.15;
        } else {
          radius = f.relevant ? 1.9 : 4.6;
          glow = f.relevant ? 1 - phaseT * 0.3 : 0;
          opacity = f.relevant ? 1 : 0.15 + ease(phaseT) * 0.7;
        }
      }
      const a = f.angle + (f.relevant && st.story === "selfrag" && st.phase >= 3 ? s.clock.elapsedTime * 0.25 : 0);
      m.position.set(Math.cos(a) * radius, f.y * (radius / 4.6), Math.sin(a) * radius);
      m.lookAt(0, m.position.y, 0);
      m.rotateZ(f.tilt * 0.3);
      const mat = m.material as MeshBasicMaterial;
      mat.opacity = opacity;
      if (halo) {
        halo.position.copy(m.position);
        (halo.material as SpriteMaterial).opacity = glow * 0.9;
        halo.scale.setScalar(1.1 + glow * 0.5);
      }
    });
  });

  return (
    <group ref={group}>
      {frags.map((f, i) => (
        <group key={i}>
          <mesh ref={(el) => { refs.current[i] = el; }}>
            <planeGeometry args={[0.62, 0.78]} />
            <meshBasicMaterial map={fragmentTexture(i + 1)} transparent depthWrite={false} side={2} toneMapped={false} />
          </mesh>
          <sprite ref={(el) => { halos.current[i] = el; }}>
            <spriteMaterial map={glyphTexture("◆", COLORS.cyan)} transparent opacity={0} depthWrite={false} blending={AdditiveBlending} />
          </sprite>
        </group>
      ))}
    </group>
  );
}
