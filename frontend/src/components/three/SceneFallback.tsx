import { cn } from "@/lib/utils";

/**
 * Static vector rendering of the Neural Core. Used when WebGL is unavailable, the context is lost, the user
 * prefers reduced motion, or while the 3D bundle loads. Pure SVG: no script, no animation.
 */
export function SceneFallback({ className, reason }: { className?: string; reason?: string }) {
  const nodes = Array.from({ length: 22 }, (_, i) => {
    const a = (i / 22) * Math.PI * 2;
    const r = i % 2 ? 150 : 118;
    return [200 + Math.cos(a) * r, 200 + Math.sin(a) * r * 0.82] as const;
  });
  return (
    <div className={cn("absolute inset-0 grid place-items-center", className)} aria-hidden data-testid="scene-fallback" data-reason={reason}>
      <svg viewBox="0 0 400 400" className="h-full max-h-[560px] w-full max-w-[560px]">
        <defs>
          <radialGradient id="fb-core" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#ffffff" />
            <stop offset="30%" stopColor="#22d3ee" />
            <stop offset="100%" stopColor="#8b5cf6" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="fb-ring" x1="0" x2="1">
            <stop offset="0" stopColor="#8b5cf6" />
            <stop offset="1" stopColor="#22d3ee" />
          </linearGradient>
        </defs>
        {nodes.map(([x, y], i) => (
          <line key={`l${i}`} x1="200" y1="200" x2={x} y2={y} stroke="#6366f1" strokeOpacity={i % 3 ? 0.12 : 0.35} />
        ))}
        {nodes.map(([x, y], i) => {
          const [nx, ny] = nodes[(i + 1) % nodes.length];
          return <line key={`n${i}`} x1={x} y1={y} x2={nx} y2={ny} stroke="#8b5cf6" strokeOpacity="0.25" />;
        })}
        <ellipse cx="200" cy="200" rx="150" ry="52" fill="none" stroke="url(#fb-ring)" strokeOpacity="0.7" transform="rotate(-18 200 200)" />
        <ellipse cx="200" cy="200" rx="122" ry="40" fill="none" stroke="#22d3ee" strokeOpacity="0.5" transform="rotate(24 200 200)" />
        <circle cx="200" cy="200" r="70" fill="url(#fb-core)" opacity="0.55" />
        <circle cx="200" cy="200" r="40" fill="none" stroke="#c4b5fd" strokeOpacity="0.6" />
        <circle cx="200" cy="200" r="13" fill="#e0f2fe" />
        {nodes.map(([x, y], i) => <circle key={`c${i}`} cx={x} cy={y} r={i % 4 ? 3 : 4.5} fill={i % 3 ? "#a78bfa" : "#22d3ee"} />)}
        <text x="200" y="64" textAnchor="middle" fontSize="20" fill="#67e8f9" opacity="0.7" fontFamily="monospace">{"</>"}</text>
        <text x="70" y="290" textAnchor="middle" fontSize="16" fill="#c4b5fd" opacity="0.6" fontFamily="monospace">{"{ }"}</text>
        <text x="334" y="300" textAnchor="middle" fontSize="16" fill="#c4b5fd" opacity="0.6" fontFamily="monospace">{"=>"}</text>
      </svg>
    </div>
  );
}
