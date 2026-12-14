"use client";
import { useEffect, useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import { Html, OrbitControls } from "@react-three/drei";
import { AdditiveBlending, BufferGeometry, Float32BufferAttribute, Group, LineBasicMaterial, LineSegments, Vector3 } from "three";
import { SceneCanvas } from "./SceneCanvas";
import { QUALITY } from "./support";
import { TYPE_STYLE, type DepEdge, type DepNode } from "@/features/dependencies/DependencyGraph";

/**
 * 3D view of the same dependency records: modules (directories) become spatial clusters, symbols are nodes, and
 * relationships are line segments. Edges touching the selected symbol are highlighted. No decorative edges are added.
 */
function Graph({ nodes, edges, selected, onSelect, reduced }: { nodes: DepNode[]; edges: DepEdge[]; selected: string | null; onSelect: (id: string) => void; reduced: boolean }) {
  const g = useRef<Group>(null);
  const positions = useMemo(() => {
    const clusters = new Map<string, DepNode[]>();
    nodes.forEach((n) => {
      const key = (n.file_path ?? n.qualified_name).split("/").slice(0, -1).join("/") || "(root)";
      clusters.set(key, [...(clusters.get(key) ?? []), n]);
    });
    const pos = new Map<string, Vector3>();
    const centers: { key: string; c: Vector3 }[] = [];
    [...clusters.entries()].forEach(([key, list], ci, all) => {
      const a = (ci / all.length) * Math.PI * 2;
      const R = all.length > 1 ? 4.2 : 0;
      const c = new Vector3(Math.cos(a) * R, Math.sin(ci * 1.3) * 1.2, Math.sin(a) * R);
      centers.push({ key, c });
      list.forEach((n, i) => {
        const phi = Math.acos(1 - (2 * (i + 0.5)) / list.length);
        const th = Math.PI * (1 + Math.sqrt(5)) * i;
        const r = 0.5 + Math.sqrt(list.length) * 0.32;
        pos.set(n.id, c.clone().add(new Vector3(Math.cos(th) * Math.sin(phi), Math.cos(phi), Math.sin(th) * Math.sin(phi)).multiplyScalar(list.length === 1 ? 0 : r)));
      });
    });
    return { pos, centers };
  }, [nodes]);

  const lines = useMemo(() => {
    const mk = (hot: boolean) => {
      const pts: number[] = [];
      edges.forEach((e) => {
        const a = positions.pos.get(e.source_symbol_id);
        const b = positions.pos.get(e.target_symbol_id);
        const isHot = !!selected && (e.source_symbol_id === selected || e.target_symbol_id === selected);
        if (a && b && isHot === hot) pts.push(a.x, a.y, a.z, b.x, b.y, b.z);
      });
      const geo = new BufferGeometry();
      geo.setAttribute("position", new Float32BufferAttribute(pts, 3));
      return new LineSegments(geo, new LineBasicMaterial({ color: hot ? "#22d3ee" : "#6366f1", transparent: true, opacity: hot ? 0.95 : 0.25, blending: AdditiveBlending, depthWrite: false }));
    };
    return [mk(false), mk(true)];
  }, [edges, positions, selected]);
  useEffect(() => () => lines.forEach((l) => { l.geometry.dispose(); (l.material as LineBasicMaterial).dispose(); }), [lines]);

  useFrame((_, dt) => {
    if (g.current && !reduced && !selected) g.current.rotation.y += dt * 0.05;
    const hot = lines[1].material as LineBasicMaterial;
    if (!reduced) hot.opacity = 0.6 + Math.sin(performance.now() / 300) * 0.35;
  });

  return (
    <group ref={g}>
      {lines.map((l, i) => <primitive key={i} object={l} />)}
      {nodes.map((n) => {
        const p = positions.pos.get(n.id)!;
        const t = TYPE_STYLE[n.is_test ? "test" : n.symbol_type] ?? TYPE_STYLE.type;
        const isSel = n.id === selected;
        return (
          <mesh key={n.id} position={p} onClick={(e) => { e.stopPropagation(); onSelect(n.id); }}
            onPointerOver={() => (document.body.style.cursor = "pointer")} onPointerOut={() => (document.body.style.cursor = "")}>
            {n.symbol_type === "class" ? <boxGeometry args={[0.26, 0.26, 0.26]} /> : n.symbol_type === "route" ? <octahedronGeometry args={[0.2]} /> : <sphereGeometry args={[0.13, 16, 16]} />}
            <meshStandardMaterial color={t.color} emissive={t.color} emissiveIntensity={isSel ? 1.6 : 0.35} />
            {isSel && (
              <Html center distanceFactor={10} position={[0, 0.35, 0]} style={{ pointerEvents: "none" }}>
                <div className="whitespace-nowrap rounded border border-cyan/60 bg-bg/90 px-2 py-0.5 font-mono text-[11px] text-fg">{n.qualified_name}</div>
              </Html>
            )}
          </mesh>
        );
      })}
      {positions.centers.map(({ key, c }) => (
        <Html key={key} center position={[c.x, c.y - 1.4, c.z]} distanceFactor={14} style={{ pointerEvents: "none" }}>
          <div className="whitespace-nowrap font-mono text-[10px] text-muted">{key}</div>
        </Html>
      ))}
    </group>
  );
}

export function DependencyScene(props: { nodes: DepNode[]; edges: DepEdge[]; selected: string | null; onSelect: (id: string) => void; reduced: boolean; onContextLost: () => void }) {
  return (
    <SceneCanvas profile={QUALITY.medium} onContextLost={props.onContextLost} camera={{ position: [0, 4, 11], fov: 45 }}>
      <ambientLight intensity={0.6} />
      <pointLight position={[5, 6, 5]} intensity={40} color="#8b5cf6" />
      <pointLight position={[-5, -3, 3]} intensity={25} color="#22d3ee" />
      <Graph {...props} />
      <OrbitControls enablePan={false} minDistance={4} maxDistance={24} enableDamping />
    </SceneCanvas>
  );
}
