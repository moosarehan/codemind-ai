"use client";
import { motion, useReducedMotion } from "motion/react";
import { useId } from "react";
import { cn } from "@/lib/utils";

type Variant = "color" | "mono" | "light";

const PALETTES: Record<Variant, { a: string; b: string; c: string; wire: string; bracket: string; node: string; core: string }> = {
  color: { a: "#C4B5FD", b: "#8B5CF6", c: "#22D3EE", wire: "#6366F1", bracket: "#22D3EE", node: "#A78BFA", core: "#22D3EE" },
  light: { a: "#7C3AED", b: "#6D28D9", c: "#0891B2", wire: "#4F46E5", bracket: "#0891B2", node: "#6D28D9", core: "#0891B2" },
  mono: { a: "currentColor", b: "currentColor", c: "currentColor", wire: "currentColor", bracket: "currentColor", node: "currentColor", core: "currentColor" },
};

const NODES: [number, number][] = [[17.9, 17.9], [12, 32], [17.9, 46.1], [32, 12], [32, 52]];

/** CodeMind AI mark: a "C" arc of neural nodes wired into an intelligence core, closed by a code bracket. */
export function LogoMark({ size = 32, variant = "color", animated = false, className, title = "CodeMind AI" }:
  { size?: number; variant?: Variant; animated?: boolean; className?: string; title?: string | null }) {
  const gid = useId().replace(/:/g, "");
  const reduce = useReducedMotion();
  const p = PALETTES[variant];
  const anim = animated && !reduce;
  return (
    <svg viewBox="0 0 64 64" width={size} height={size} className={className} role={title ? "img" : undefined}
      aria-label={title ?? undefined} aria-hidden={title ? undefined : true}>
      <defs>
        <linearGradient id={gid} x1="10" y1="10" x2="54" y2="54" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor={p.a} />
          <stop offset="0.55" stopColor={p.b} />
          <stop offset="1" stopColor={p.c} />
        </linearGradient>
      </defs>
      <g stroke={p.wire} strokeWidth="1.4" strokeLinecap="round" opacity="0.75">
        {NODES.map(([x, y], i) => (
          <motion.line key={i} x1="32" y1="32" x2={x} y2={y}
            initial={anim ? { pathLength: 0, opacity: 0 } : false} animate={{ pathLength: 1, opacity: 1 }}
            transition={{ duration: 0.5, delay: 0.5 + i * 0.06 }} />
        ))}
      </g>
      <motion.path d="M46.1 17.9A20 20 0 1 0 46.1 46.1" fill="none" stroke={`url(#${gid})`} strokeWidth="4.2" strokeLinecap="round"
        initial={anim ? { pathLength: 0 } : false} animate={{ pathLength: 1 }} transition={{ duration: 0.9, ease: [0.16, 1, 0.3, 1] }} />
      <motion.path d="M41 25.5 47.5 32 41 38.5" fill="none" stroke={p.bracket} strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round"
        initial={anim ? { opacity: 0, x: -4 } : false} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.4, delay: 0.75 }} />
      <g fill={p.node}>
        {NODES.map(([x, y], i) => (
          <motion.circle key={i} cx={x} cy={y} r="2.8" initial={anim ? { scale: 0 } : false} animate={{ scale: 1 }}
            transition={{ delay: 0.35 + i * 0.07, type: "spring", stiffness: 400, damping: 18 }} style={{ transformOrigin: `${x}px ${y}px` }} />
        ))}
      </g>
      <circle cx="32" cy="32" r="5.2" fill={p.core} />
      <motion.circle cx="32" cy="32" r="8.5" fill="none" stroke={p.core} strokeWidth="1.2" strokeOpacity="0.35"
        animate={anim ? { r: [8.5, 10.5, 8.5], strokeOpacity: [0.35, 0.1, 0.35] } : undefined}
        transition={anim ? { duration: 3.2, repeat: Infinity, ease: "easeInOut" } : undefined} />
    </svg>
  );
}

export function Logo({ size = 28, animated, className, compact }: { size?: number; animated?: boolean; className?: string; compact?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark size={size} animated={animated} title={compact ? "CodeMind AI" : null} />
      {!compact && (
        <span className="text-[15px] font-semibold tracking-tight text-fg">
          CodeMind <span className="text-cyan">AI</span>
        </span>
      )}
    </span>
  );
}
