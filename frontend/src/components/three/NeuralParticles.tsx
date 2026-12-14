"use client";
import { useEffect, useMemo, useRef } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { AdditiveBlending, BufferGeometry, Color, Float32BufferAttribute, InstancedMesh, LineSegments, Object3D, Points, Vector3 } from "three";
import { COLORS, useSceneState } from "./scene-state";
import { dotTexture } from "./textures";

/** Fibonacci-sphere positions: an even, deterministic shell of neural nodes. */
function shell(count: number, radius: number) {
  const pts: Vector3[] = [];
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < count; i++) {
    const y = 1 - (i / (count - 1)) * 2;
    const r = Math.sqrt(1 - y * y);
    const th = golden * i;
    const jitter = 1 + Math.sin(i * 12.9898) * 0.08;
    pts.push(new Vector3(Math.cos(th) * r, y, Math.sin(th) * r).multiplyScalar(radius * jitter));
  }
  return pts;
}

/**
 * Neural nodes (instanced) on a shell around the core, wired to near neighbours and to the core. Nodes near the
 * pointer are highlighted and their links brighten (screen-space proximity, computed per frame for ~64 nodes).
 */
export function NeuralNetwork({ count }: { count: number }) {
  const mesh = useRef<InstancedMesh>(null);
  const lines = useRef<LineSegments>(null);
  const state = useSceneState();
  const { camera } = useThree();
  const nodes = useMemo(() => shell(count, 3.05), [count]);
  const links = useMemo(() => {
    const pairs: [number, number][] = [];
    nodes.forEach((p, i) => {
      const near = nodes
        .map((q, j) => ({ j, d: p.distanceTo(q) }))
        .filter((x) => x.j > i)
        .sort((a, b) => a.d - b.d)
        .slice(0, 2);
      near.forEach((n) => pairs.push([i, n.j]));
    });
    return pairs;
  }, [nodes]);
  const lineGeom = useMemo(() => {
    const g = new BufferGeometry();
    const pos: number[] = [];
    const col: number[] = [];
    const base = new Color(COLORS.indigo);
    links.forEach(([a, b]) => {
      pos.push(...nodes[a].toArray(), ...nodes[b].toArray());
      col.push(base.r, base.g, base.b, base.r, base.g, base.b);
    });
    nodes.forEach((p, i) => {
      if (i % 4 !== 0) return;
      pos.push(0, 0, 0, ...p.toArray());
      col.push(0.1, 0.5, 0.6, base.r, base.g, base.b);
    });
    g.setAttribute("position", new Float32BufferAttribute(pos, 3));
    g.setAttribute("color", new Float32BufferAttribute(col, 3));
    return g;
  }, [links, nodes]);

  const dummy = useMemo(() => new Object3D(), []);
  const tmp = useMemo(() => new Vector3(), []);
  const cViolet = useMemo(() => new Color(COLORS.lilac), []);
  const cCyan = useMemo(() => new Color(COLORS.cyan), []);
  const cMix = useMemo(() => new Color(), []);
  const highlight = useMemo(() => new Float32Array(count), [count]);

  useEffect(() => () => lineGeom.dispose(), [lineGeom]);

  useFrame((s) => {
    const st = state.current;
    const m = mesh.current;
    if (!m) return;
    const parent = m.parent;
    for (let i = 0; i < nodes.length; i++) {
      tmp.copy(nodes[i]);
      if (parent) tmp.applyMatrix4(parent.matrixWorld);
      tmp.project(camera);
      const d = st.pointerActive ? Math.hypot(tmp.x - st.rawPointer.x, tmp.y - st.rawPointer.y) : 9;
      const target = d < 0.22 ? 1 : 0;
      highlight[i] += (target - highlight[i]) * 0.12;
      const pulse = st.reduced ? 0 : Math.sin(s.clock.elapsedTime * 1.6 + i) * 0.15;
      dummy.position.copy(nodes[i]);
      dummy.scale.setScalar(0.045 * (1 + highlight[i] * 1.6 + pulse));
      dummy.updateMatrix();
      m.setMatrixAt(i, dummy.matrix);
      cMix.copy(cViolet).lerp(cCyan, highlight[i]);
      m.setColorAt(i, cMix);
    }
    m.instanceMatrix.needsUpdate = true;
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
    if (lines.current) {
      const mat = lines.current.material as { opacity: number };
      const hot = Math.max(...highlight);
      mat.opacity = 0.22 + hot * 0.35 + st.energy * 0.25;
    }
  });

  return (
    <group>
      <instancedMesh ref={mesh} args={[undefined, undefined, count]}>
        <sphereGeometry args={[1, 12, 12]} />
        <meshBasicMaterial toneMapped={false} />
      </instancedMesh>
      <lineSegments ref={lines} geometry={lineGeom}>
        <lineBasicMaterial vertexColors transparent opacity={0.25} blending={AdditiveBlending} depthWrite={false} />
      </lineSegments>
    </group>
  );
}

/** Distant star dust giving depth; a single Points draw call. */
export function StarField({ count }: { count: number }) {
  const ref = useRef<Points>(null);
  const state = useSceneState();
  const geom = useMemo(() => {
    const g = new BufferGeometry();
    const pos = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const r = 9 + ((Math.sin(i * 78.233) + 1) / 2) * 16;
      const th = i * 2.399963;
      const y = ((Math.sin(i * 12.9898) + 1) / 2) * 2 - 1;
      const k = Math.sqrt(1 - y * y);
      pos.set([Math.cos(th) * k * r, y * r * 0.6, Math.sin(th) * k * r], i * 3);
    }
    g.setAttribute("position", new Float32BufferAttribute(pos, 3));
    return g;
  }, [count]);
  useEffect(() => () => geom.dispose(), [geom]);
  useFrame((_, dt) => {
    if (ref.current && !state.current.reduced) ref.current.rotation.y += dt * 0.006;
  });
  return (
    <points ref={ref} geometry={geom}>
      <pointsMaterial size={0.06} map={dotTexture()} color={COLORS.lilac} transparent opacity={0.55} depthWrite={false} blending={AdditiveBlending} sizeAttenuation />
    </points>
  );
}
