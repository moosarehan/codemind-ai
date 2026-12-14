# CodeMind AI design system

Brand: **CodeMind AI** — *Understand every line. Trust every answer.* Dark-first, evidence-driven, restrained motion.

## Logo

An original mark (no third-party marks): a gradient **“C” arc** whose ends and joints are **neural nodes**, each wired
to a central **intelligence core**, closed by a **code bracket** `>` in the C’s opening — AI understanding code.

| Asset | File |
|---|---|
| Primary full-colour (transparent) | `public/branding/codemind-logo.svg` |
| Dark-background tile | `public/branding/codemind-logo-dark-bg.svg` |
| Light-background tile | `public/branding/codemind-logo-light-bg.svg` |
| Monochrome (white / black) | `public/branding/codemind-logo-mono-white.svg`, `…-mono-black.svg` |
| Wordmarks | `public/branding/codemind-wordmark-dark-bg.svg`, `…-light-bg.svg` |
| App icon / SVG favicon | `public/branding/codemind-app-icon.svg`, `src/app/icon.svg` |
| Animated variant | `<LogoMark animated />` in `src/components/branding/Logo.tsx` (arc draws, nodes pop, core pulses; static under reduced motion) |

## Colour tokens (`src/app/globals.css`)

Dark (default) → Light overrides live under `.light`. Tailwind utilities map to tokens (`bg-surface`, `text-fg-2`, `text-violet-text`, …).

| Token | Dark | Light | Use |
|---|---|---|---|
| bg / bg-2 | `#080B12` / `#0D111C` | `#F7F8FB` / `#EEF1F6` | page / secondary background |
| surface / surface-2 | `#121827` / `#182033` | `#FFFFFF` / `#F3F5F9` | cards, elevated surfaces |
| input | `#0F1521` | `#FFFFFF` | form fields |
| border / border-strong | `#252E40` / `#34405A` | `#D9DFE9` / `#C3CCDB` | hairlines |
| fg / fg-2 / muted | `#F1F5F9` / `#A0AEC0` / `#8593A8`* | `#0B1120` / `#334155` / `#55627A` | text hierarchy |
| violet / violet-text | `#8B5CF6` / `#A78BFA` | `#7C3AED` / `#6D28D9` | primary accent, active nav, citations |
| cyan | `#22D3EE` | `#0E7490` | AI activity, focus ring, highlights |
| indigo | `#6366F1` | `#4F46E5` | supporting accent |
| success / warning / error text | `#4ADE80` / `#FBBF24` / `#FB7185` | `#15803D` / `#B45309` / `#BE123C` | real states only, always with an icon + label |

\* The brief’s `#77849A` measured 4.29:1 on `surface-2`; it was lifted to `#8593A8`.

### Measured contrast (WCAG 2.2, computed with the relative-luminance formula)

| Pair | Ratio |
|---|---|
| fg on bg / surface / surface-2 (dark) | 17.97 / 16.17 / 14.82 |
| fg-2 on bg / surface / surface-2 | 8.73 / 7.85 / 7.20 |
| muted on bg / surface / surface-2 | 6.31 / 5.68 / 5.21 |
| violet-text on surface | 6.51 |
| cyan / success / warning / error text on surface | 9.80 / 10.16 / 10.61 / 6.58 |
| white on primary button gradient `#7C3AED → #4F46E5` | 5.70 → 6.29 (the original `#8B5CF6` was 4.23, so the button uses the darker pair) |
| white on danger button `#E11D48` | ≈ 4.7 |
| light theme: fg / fg-2 / muted on bg | 17.73 / 9.75 / 5.79 |
| light theme: violet-text / success / warning / error / cyan on bg | 6.69 / 4.72 / 4.73 / 5.92 / 5.05 |

## Typography

Geist Sans (UI) and Geist Mono (code, SHAs, metadata) via `next/font` from the `geist` package (self-hosted).
Landing H1 40–60px, tracking −0.035em · page titles 20–24px semibold · section/card titles 14px semibold ·
body 14px · metadata 11–12px · code 12–13px mono · labels 12px medium.

## Layout

Authenticated shell: collapsible sidebar (64px ↔ 256px, persisted), 56px topbar with breadcrumbs, repository/branch/
snapshot, indexing status and `Ctrl K`. Chat and Explorer use resizable panels (sizes persisted by
react-resizable-panels); below 1024px panels become tabs or drawers. Content max width 1280px on dashboards.

## Motion (`src/config/motion.ts`)

| Kind | Duration | Examples |
|---|---|---|
| micro | 150 ms | hover, press, toggles |
| component | 240 ms | dialogs, tabs indicator, panels, list items |
| page | 360 ms | route/section reveal |
| hero | ≤ 1.2 s, non-blocking | logo draw, landing reveals |

Ease `cubic-bezier(0.16, 1, 0.3, 1)`. Global reduced-motion support: OS preference **or** in-app setting
(Settings → Appearance) disables CSS animation, sets Motion to `reducedMotion="always"`, and swaps all 3D scenes for
static SVG. Nothing animates continuously except the 3D scenes (paused off-screen/hidden tab) and live progress.

## 3D (Three.js + React Three Fiber)

`src/components/three/`: `NeuralCore` (public wrapper, dynamic import, labels/captions), `NeuralCoreScene`
(composition + pointer parallax + camera drift + Self-RAG concept loop), `IntelligenceCore` (holographic Fresnel shell
shader, icosahedron lattice, nucleus, reflection rings), `NeuralParticles` (instanced neural nodes with pointer
proximity highlighting, star field), `DataStreams` (bezier data paths + travelling particles), `OrbitingSymbols`
(canvas-generated code glyphs and abstract file cards), `SpatialGrid` (procedural grid shader), `SceneLighting`,
`SceneCanvas` (DPR caps, PerformanceMonitor, pause when hidden, context-loss), `SceneFallback` (static SVG),
`RepositoryConstellation`, `DependencyScene`. Quality tiers low/medium/high/auto control DPR, node/particle counts and
bloom. The Self-RAG sequence is labelled “Conceptual animation · not live computation”.

## Components

`components/ui`: Button (cva variants), Input/Textarea/Select, Card, Badge (icon + text), Progress (determinate or
indeterminate), Skeleton, EmptyState, ErrorNote, Notice, Dialog/ConfirmDialog (Radix, focus-trapped), Tooltip, Tabs
(animated indicator), Menu. `components/layout`: AppShell, Sidebar, Topbar, CommandPalette.
