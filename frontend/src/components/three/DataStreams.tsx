"use client";
import { useEffect, useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import { AdditiveBlending, BufferGeometry, Color, Float32BufferAttribute, Line, LineBasicMaterial, Points, QuadraticBezierCurve3, Vector3 } from "three";
import { COLORS, useSceneState } from "./scene-state";
import { dotTexture } from "./textures";

const STREAMS = 10;

/** Curved data paths from the outer shell into the core, with particles travelling inward along them. */
export function DataStreams({ particles }: { particles: number }) {
  const state = useSceneState();
  const pointsRef = useRef<Points>(null);
  const curves = useMemo(
    () => Array.from({ length: STREAMS }, (_, i) => {
      const a = (i / STREAMS) * Math.PI * 2;
      const y = Math.sin(i * 1.3) * 1.8;
      const start = new Vector3(Math.cos(a) * 4.4, y, Math.sin(a) * 4.4);
      const ctrl = new Vector3(Math.cos(a + 0.9) * 2.6, y * 1.4 + 0.6, Math.sin(a + 0.9) * 2.6);
      return new QuadraticBezierCurve3(start, ctrl, new Vector3(0, 0, 0));
    }),
    [],
  );
  const lines = useMemo(
    () => curves.map((c, i) => {
      const g = new BufferGeometry().setFromPoints(c.getPoints(48));
      const m = new LineBasicMaterial({ color: i % 2 ? COLORS.cyan : COLORS.violet, transparent: true, opacity: 0.18, blending: AdditiveBlending, depthWrite: false });
      return new Line(g, m);
    }),
    [curves],
  );
  const seeds = useMemo(() => Array.from({ length: particles }, (_, i) => ({ curve: i % STREAMS, offset: (i * 0.618) % 1, speed: 0.08 + ((i * 37) % 10) / 100 })), [particles]);
  const geom = useMemo(() => {
    const g = new BufferGeometry();
    g.setAttribute("position", new Float32BufferAttribute(new Float32Array(particles * 3), 3));
    return g;
  }, [particles]);
  const tmp = useMemo(() => new Vector3(), []);
  const color = useMemo(() => new Color(COLORS.cyan), []);

  useEffect(() => () => {
    geom.dispose();
    lines.forEach((l) => {
      l.geometry.dispose();
      (l.material as LineBasicMaterial).dispose();
    });
  }, [geom, lines]);

  useFrame((s) => {
    const st = state.current;
    const t = st.reduced ? 0 : s.clock.elapsedTime;
    const boost = st.story === "selfrag" && (st.phase === 3 || st.phase === 4) ? 1 : st.energy;
    const pos = geom.getAttribute("position") as Float32BufferAttribute;
    seeds.forEach((p, i) => {
      const u = (p.offset + t * p.speed * (1 + boost)) % 1;
      curves[p.curve].getPoint(u, tmp);
      pos.setXYZ(i, tmp.x, tmp.y, tmp.z);
    });
    pos.needsUpdate = true;
    lines.forEach((l) => {
      (l.material as LineBasicMaterial).opacity = 0.14 + boost * 0.3;
    });
  });

  return (
    <group>
      {lines.map((l, i) => <primitive key={i} object={l} />)}
      <points ref={pointsRef} geometry={geom}>
        <pointsMaterial size={0.11} map={dotTexture()} color={color} transparent opacity={0.95} depthWrite={false} blending={AdditiveBlending} toneMapped={false} />
      </points>
    </group>
  );
}
