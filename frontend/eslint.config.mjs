import next from "eslint-config-next";

const config = [
  { ignores: [".next/**", "node_modules/**", "public/monaco/**", "next-env.d.ts"] },
  ...next,
  {
    // React Three Fiber mutates Three.js objects (uniforms, matrices, buffers) inside useFrame callbacks, which run
    // outside React rendering. That is the library's documented pattern, so the React Compiler immutability rule
    // does not apply to these scene modules.
    files: ["src/components/three/**/*.{ts,tsx}"],
    rules: { "react-hooks/immutability": "off" },
  },
  {
    rules: {
      "@next/next/no-img-element": "off",
      "react/no-danger": "error",
    },
  },
];
export default config;
