"use client";
import { useRef } from "react";
import { useFrame } from "@react-three/fiber";
import type { PointLight } from "three";
import { COLORS, useSceneState } from "./scene-state";

/** Violet key light, cyan rim light and a soft indigo fill; the key light breathes with the core energy. */
export function SceneLighting() {
  const key = useRef<PointLight>(null);
  const state = useSceneState();
  useFrame(() => {
    if (key.current) key.current.intensity = 18 + state.current.energy * 14;
  });
  return (
    <>
      <ambientLight intensity={0.25} color={COLORS.indigo} />
      <pointLight ref={key} position={[3, 2.5, 4]} color={COLORS.violet} intensity={18} distance={20} decay={1.6} />
      <pointLight position={[-4, -1.5, 2]} color={COLORS.cyan} intensity={12} distance={18} decay={1.6} />
      <directionalLight position={[0, 6, -4]} color={COLORS.indigo} intensity={0.6} />
    </>
  );
}
