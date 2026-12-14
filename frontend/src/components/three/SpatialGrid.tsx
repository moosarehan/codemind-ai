"use client";
import { useMemo } from "react";
import { Color, DoubleSide, ShaderMaterial } from "three";
import { useFrame } from "@react-three/fiber";
import { COLORS } from "./scene-state";

/** Infinite-looking perspective grid floor that fades with distance (procedural shader, no textures). */
export function SpatialGrid({ y = -3.2 }: { y?: number }) {
  const mat = useMemo(
    () =>
      new ShaderMaterial({
        transparent: true,
        depthWrite: false,
        side: DoubleSide,
        uniforms: { uColor: { value: new Color(COLORS.violet) }, uTime: { value: 0 } },
        vertexShader: `varying vec2 vUv; varying vec3 vWorld; void main(){ vUv = uv; vec4 w = modelMatrix * vec4(position,1.0); vWorld = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`,
        fragmentShader: `
          uniform vec3 uColor; uniform float uTime; varying vec3 vWorld;
          float grid(vec2 p, float s){ vec2 g = abs(fract(p / s - 0.5) - 0.5) / fwidth(p / s); return 1.0 - min(min(g.x, g.y), 1.0); }
          void main(){
            float d = length(vWorld.xz);
            float fade = smoothstep(16.0, 2.0, d);
            float g = grid(vWorld.xz, 1.0) * 0.55 + grid(vWorld.xz, 4.0) * 0.45;
            float ring = smoothstep(0.06, 0.0, abs(fract(d * 0.18 - uTime * 0.08) - 0.5)) * 0.25;
            gl_FragColor = vec4(uColor, (g * 0.35 + ring) * fade);
          }`,
      }),
    [],
  );
  useFrame((s) => {
    mat.uniforms.uTime.value = s.clock.elapsedTime;
  });
  return (
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, y, 0]} material={mat}>
      <planeGeometry args={[40, 40, 1, 1]} />
    </mesh>
  );
}
