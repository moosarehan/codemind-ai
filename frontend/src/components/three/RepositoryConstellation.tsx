"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { useFrame } from "@react-three/fiber";
import { Html } from "@react-three/drei";
import { AdditiveBlending, BufferGeometry, Group, Line, LineBasicMaterial, Vector3 } from "three";
import { useRouter } from "next/navigation";
import { SceneCanvas } from "./SceneCanvas";
import { QUALITY } from "./support";
import { COLORS } from "./scene-state";
import type { Repository } from "@/types/api";

function LinkLine({ to }: { to: [number, number, number] }) {
  const line = useMemo(() => new Line(new BufferGeometry().setFromPoints([new Vector3(), new Vector3(-to[0], -to[1], -to[2])]),
    new LineBasicMaterial({ color: COLORS.indigo, transparent: true, opacity: 0.4, blending: AdditiveBlending })), [to]);
  useEffect(() => () => { line.geometry.dispose(); (line.material as LineBasicMaterial).dispose(); }, [line]);
  return <primitive object={line} />;
}

function Nodes({ repos, onPick }: { repos: Repository[]; onPick: (id: string) => void }) {
  const g = useRef<Group>(null);
  const [hover, setHover] = useState<string | null>(null);
  const placed = useMemo(() => {
    const maxChunks = Math.max(1, ...repos.map((r) => r.active_snapshot?.chunk_count ?? 0));
    return repos.map((r, i) => {
      const a = (i / Math.max(1, repos.length)) * Math.PI * 2;
      const rad = repos.length === 1 ? 0 : 2.2;
      return { r, pos: [Math.cos(a) * rad, Math.sin(i * 1.7) * 0.6, Math.sin(a) * rad] as [number, number, number], size: 0.25 + 0.45 * Math.sqrt((r.active_snapshot?.chunk_count ?? 0) / maxChunks) };
    });
  }, [repos]);
  useFrame((_, dt) => {
    if (g.current) g.current.rotation.y += dt * 0.08;
  });
  return (
    <group ref={g}>
      <mesh>
        <sphereGeometry args={[0.18, 24, 24]} />
        <meshBasicMaterial color={COLORS.cyan} toneMapped={false} />
      </mesh>
      {placed.map(({ r, pos, size }) => (
        <group key={r.id} position={pos}>
          <LinkLine to={pos} />
          <mesh onClick={(e) => { e.stopPropagation(); onPick(r.id); }} onPointerOver={() => { setHover(r.id); document.body.style.cursor = "pointer"; }}
            onPointerOut={() => { setHover(null); document.body.style.cursor = ""; }} scale={hover === r.id ? 1.2 : 1}>
            <icosahedronGeometry args={[size, 2]} />
            <meshStandardMaterial color={r.active_snapshot?.status === "READY" ? COLORS.violet : "#475569"} emissive={hover === r.id ? COLORS.cyan : COLORS.violet} emissiveIntensity={hover === r.id ? 1.2 : 0.35} wireframe={r.active_snapshot?.status !== "READY"} />
          </mesh>
          <Html center distanceFactor={9} position={[0, size + 0.35, 0]} style={{ pointerEvents: "none" }}>
            <div className="whitespace-nowrap rounded-md border border-border bg-bg/80 px-2 py-0.5 font-mono text-[11px] text-fg-2">{r.name}</div>
          </Html>
        </group>
      ))}
    </group>
  );
}

/** Optional 3D view of the user's repositories (node size ~ indexed chunks). The list next to it is the accessible equivalent. */
export function RepositoryConstellation({ repos, onContextLost }: { repos: Repository[]; onContextLost: () => void }) {
  const router = useRouter();
  return (
    <SceneCanvas profile={QUALITY.low} onContextLost={onContextLost} camera={{ position: [0, 2.2, 6], fov: 45 }}>
      <ambientLight intensity={0.6} />
      <pointLight position={[3, 4, 3]} intensity={30} color={COLORS.violet} />
      <pointLight position={[-3, -2, 2]} intensity={15} color={COLORS.cyan} />
      <Nodes repos={repos} onPick={(id) => router.push(`/explorer?repo=${encodeURIComponent(id)}`)} />
    </SceneCanvas>
  );
}
