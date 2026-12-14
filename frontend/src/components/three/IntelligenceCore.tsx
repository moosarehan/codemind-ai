"use client";
import { useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import { AdditiveBlending, Color, DoubleSide, EdgesGeometry, Group, IcosahedronGeometry, Mesh, ShaderMaterial } from "three";
import { COLORS, useSceneState } from "./scene-state";

const holoVertex = /* glsl */ `
  varying vec3 vNormal;
  varying vec3 vView;
  varying vec3 vPos;
  void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vNormal = normalize(normalMatrix * normal);
    vView = normalize(-mv.xyz);
    vPos = position;
    gl_Position = projectionMatrix * mv;
  }
`;
const holoFragment = /* glsl */ `
  uniform float uTime;
  uniform float uEnergy;
  uniform vec3 uColorA;
  uniform vec3 uColorB;
  varying vec3 vNormal;
  varying vec3 vView;
  varying vec3 vPos;
  void main() {
    float fresnel = pow(1.0 - max(dot(vNormal, vView), 0.0), 2.2);
    float scan = smoothstep(0.92, 1.0, sin(vPos.y * 26.0 - uTime * 2.2) * 0.5 + 0.5) * 0.35;
    vec3 col = mix(uColorA, uColorB, clamp(vPos.y * 0.6 + 0.5, 0.0, 1.0));
    float a = fresnel * (0.55 + uEnergy * 0.4) + scan * 0.35 + 0.015;
    gl_FragColor = vec4(col * (0.6 + uEnergy * 0.4), clamp(a, 0.0, 0.85));
  }
`;

/** The geometric intelligence core: a holographic shell, a wireframe icosahedron lattice and a bright nucleus. */
export function IntelligenceCore() {
  const group = useRef<Group>(null);
  const lattice = useRef<Group>(null);
  const nucleus = useRef<Mesh>(null);
  const state = useSceneState();

  const shellMat = useMemo(
    () =>
      new ShaderMaterial({
        vertexShader: holoVertex,
        fragmentShader: holoFragment,
        transparent: true,
        depthWrite: false,
        blending: AdditiveBlending,
        side: DoubleSide,
        uniforms: { uTime: { value: 0 }, uEnergy: { value: 0 }, uColorA: { value: new Color(COLORS.violet) }, uColorB: { value: new Color(COLORS.cyan) } },
      }),
    [],
  );
  const edges = useMemo(() => new EdgesGeometry(new IcosahedronGeometry(0.95, 1)), []);
  const innerEdges = useMemo(() => new EdgesGeometry(new IcosahedronGeometry(0.55, 0)), []);

  useFrame((s, dt) => {
    const st = state.current;
    const speed = st.reduced ? 0 : 1;
    shellMat.uniforms.uTime.value = s.clock.elapsedTime;
    shellMat.uniforms.uEnergy.value = st.energy;
    if (group.current) group.current.rotation.y += dt * 0.12 * speed;
    if (lattice.current) {
      lattice.current.rotation.x += dt * 0.18 * speed;
      lattice.current.rotation.z -= dt * 0.1 * speed;
    }
    if (nucleus.current) {
      const k = 1 + st.energy * 0.25 + Math.sin(s.clock.elapsedTime * 2.2) * 0.03 * speed;
      nucleus.current.scale.setScalar(k);
    }
  });

  return (
    <group ref={group}>
      <mesh material={shellMat}>
        <sphereGeometry args={[1.25, 64, 64]} />
      </mesh>
      <group ref={lattice}>
        <lineSegments geometry={edges}>
          <lineBasicMaterial color={COLORS.lilac} transparent opacity={0.55} />
        </lineSegments>
        <lineSegments geometry={innerEdges} rotation={[0.6, 0.3, 0]}>
          <lineBasicMaterial color={COLORS.cyan} transparent opacity={0.7} />
        </lineSegments>
      </group>
      <mesh ref={nucleus}>
        <icosahedronGeometry args={[0.32, 3]} />
        <meshStandardMaterial color="#ffffff" emissive={COLORS.cyan} emissiveIntensity={3.2} roughness={0.2} metalness={0.1} toneMapped={false} />
      </mesh>
    </group>
  );
}

/** Layered rings: the inner ring stands for retrieval, the outer ring for verification. */
export function ReflectionRings() {
  const a = useRef<Mesh>(null);
  const b = useRef<Mesh>(null);
  const c = useRef<Mesh>(null);
  const state = useSceneState();
  useFrame((_, dt) => {
    const st = state.current;
    const sp = (st.reduced ? 0 : 1) * (1 + st.energy * 2.5);
    if (a.current) a.current.rotation.z += dt * 0.35 * sp;
    if (b.current) b.current.rotation.z -= dt * 0.22 * sp;
    if (c.current) c.current.rotation.z += dt * 0.12 * sp;
  });
  return (
    <group>
      <mesh ref={a} rotation={[Math.PI / 2.3, 0.2, 0]}>
        <torusGeometry args={[1.75, 0.012, 8, 160]} />
        <meshBasicMaterial color={COLORS.cyan} transparent opacity={0.85} toneMapped={false} />
      </mesh>
      <mesh ref={b} rotation={[Math.PI / 1.8, -0.5, 0.3]}>
        <torusGeometry args={[2.15, 0.009, 8, 180]} />
        <meshBasicMaterial color={COLORS.violet} transparent opacity={0.75} toneMapped={false} />
      </mesh>
      <mesh ref={c} rotation={[Math.PI / 2, 0.9, -0.2]}>
        <torusGeometry args={[2.6, 0.006, 8, 200]} />
        <meshBasicMaterial color={COLORS.indigo} transparent opacity={0.5} />
      </mesh>
    </group>
  );
}
