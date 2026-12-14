"use client";
import { motion } from "motion/react";
import type { ReactNode } from "react";
import { motionTokens } from "@/config/motion";

/** Scroll-triggered entrance (once). Honors reduced motion through the global MotionConfig. */
export function Reveal({ children, delay = 0, className }: { children: ReactNode; delay?: number; className?: string }) {
  return (
    <motion.div className={className} initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }} transition={{ duration: motionTokens.page, delay, ease: motionTokens.ease }}>
      {children}
    </motion.div>
  );
}

/** Route-level fade/slide for workspace pages. */
export function PageTransition({ children, id }: { children: ReactNode; id: string }) {
  return (
    <motion.div key={id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: motionTokens.page, ease: motionTokens.ease }} className="h-full">
      {children}
    </motion.div>
  );
}
