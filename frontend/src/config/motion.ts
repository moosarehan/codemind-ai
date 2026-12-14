// Standard motion timings (seconds). Configurable in one place; Motion respects reduced-motion via MotionConfig.
export const motionTokens = {
  micro: 0.15, // hover, press, toggles (120–180 ms)
  component: 0.24, // dropdowns, panels, cards (180–300 ms)
  page: 0.36, // route transitions (250–450 ms)
  hero: 1.2, // non-blocking cinematic entrances
  ease: [0.16, 1, 0.3, 1] as [number, number, number, number],
  stagger: 0.05,
};

export const fadeUp = {
  hidden: { opacity: 0, y: 10 },
  show: { opacity: 1, y: 0, transition: { duration: motionTokens.component, ease: motionTokens.ease } },
};

export const staggerContainer = (stagger = motionTokens.stagger) => ({
  hidden: {},
  show: { transition: { staggerChildren: stagger } },
});
