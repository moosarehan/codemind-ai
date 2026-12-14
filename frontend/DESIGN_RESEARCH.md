# Design research — CodeMind AI frontend

Research was done on 2026-12-14 in the built-in browser of the development environment. **The browser pane was hidden
during the session, so screenshots timed out**; observations below come from the rendered DOM and computed styles
(fonts, colours, headings, element counts) collected with JavaScript on the live pages. Because no frames were
captured, **motion and animation behaviour were not observed** and nothing below claims otherwise.

## Websites inspected

| Site | What was measured on the live page |
|---|---|
| https://linear.app/ | Font stack `Inter Variable`, H1 weight 590 with negative tracking (-0.288px at a narrow viewport), dense section headings ("Build on a shared foundation…", "Review more than just code…"), 67 `prefers-reduced-motion` rules in its stylesheets, no `<canvas>`/`<video>` on load. |
| https://vercel.com/ | `GeistSans` font, pure black background (`rgb(0,0,0)`), H1 64px / weight 400 / letter-spacing -3.84px ("Agentic Infrastructure"), one `<canvas>`, 47 inline SVGs, 9 of the first 800 elements use `linear-gradient` backgrounds (grid/line motifs), 22 reduced-motion rules. |
| https://www.raycast.com/ | `Inter` font, near-black background `rgb(7,8,10)`, H1 64px / 600 ("Your shortcut to everything."), one `<canvas>`, visible `Ctrl` + `K` keycaps rendered as `<kbd>`, 18 reduced-motion rules, sections for AI Chat / Quick AI / AI Extensions. |
| https://cursor.com/ | Custom `CursorGothic` font, warm dark background `rgb(20,18,11)` with off-white text, two `<video>` elements (product demos as video, not WebGL), agent-centric section copy. |
| https://reactflow.dev/ | A live React Flow instance in the hero: 4 nodes, 6 handles, 3 animated edges, no controls/minimap on the hero. |
| https://threejs.org/examples/ | 621 example links grouped as webgl, webgl/postprocessing, webgl/advanced, webgl/tsl, webgpu, …; relevant references include `webgl_instancing_performance`, `webgl_instancing_dynamic`, `webgl_interactive_points`, `webgl_lines_fat`, `webgl_geometry_extrude_splines`. |

Not inspected in this session: github.com, ui.aceternity.com, magicui.design, ui.shadcn.com. No code, assets or styles
were copied from any of them (see THIRD_PARTY_NOTICES.md).

## Observations → decisions

| Observation | Decision for CodeMind |
|---|---|
| All dark dev-tool sites use near-black, slightly tinted backgrounds rather than pure grey. | `#080B12` base with blue-violet tint, three elevation steps (`#0D111C`, `#121827`, `#182033`). |
| Vercel and Linear use tight negative tracking on large headings, normal tracking in product UI. | `tracking-[-0.035em]` only on landing H1; app titles are 20–24px with mild tracking. |
| Vercel uses Geist; Linear/Raycast use Inter. | Geist Sans + Geist Mono via the `geist` npm package (self-hosted by next/font; no Google Fonts request). |
| Raycast shows the `Ctrl K` affordance as keycaps. | Topbar search button shows `Ctrl` `K` keycaps; palette built with `cmdk`. |
| Every inspected site ships many `prefers-reduced-motion` rules. | Global reduced-motion CSS, Motion `MotionConfig`, an in-app motion setting, and static SVG replacement for every 3D scene. |
| Cursor demonstrates product with video; Vercel/Raycast with a single canvas. | One WebGL canvas per view, lazy-loaded, paused when off-screen or the tab is hidden. |
| React Flow hero uses animated edges to show flow. | Executed LangGraph route uses animated dashed overlay edges; untaken edges are dimmed, not removed. |
| three.js instancing examples. | Neural nodes are an `InstancedMesh` (one draw call); particles are a single `Points`. |

## Colour and typography

Palette from the brief, with one contrast adjustment: muted text was lifted from `#77849A` to `#8593A8` so 11–12px
metadata keeps ≥ 4.5:1 on surfaces (see DESIGN_SYSTEM.md for the table). Accents: violet `#8B5CF6` (primary/actions),
cyan `#22D3EE` (AI activity, focus ring, citations), indigo `#6366F1` (secondary). Semantic colours are used only for
real states and are always paired with an icon and text.

## Interaction patterns adopted

Sidebar with animated active indicator (shared layout animation), breadcrumb topbar, command palette, keyboard "g"
sequences (g d, g c, g e, g h, g r, g s), resizable panels in chat and explorer, drawers on mobile, toasts for
background results, destructive actions behind confirmation dialogs (type-to-confirm for repository deletion).

## Accessibility and performance considerations

WCAG 2.2 AA target, visible focus ring (cyan, 2px), skip link, Radix primitives for focus trapping, `aria-live` for
streaming status, text alternatives for graph and 3D views (timeline, lists), no colour-only status. 3D: DPR capped
per quality tier, `PerformanceMonitor` lowers DPR on frame drops, no textures downloaded (canvas-generated), WebGL
context-loss handled, scene modules code-split. Monaco is self-hosted and lazy-loaded.

## Sources

- https://linear.app/ · https://vercel.com/ · https://www.raycast.com/ · https://cursor.com/ · https://reactflow.dev/ · https://threejs.org/examples/
- https://nextjs.org/docs/app/guides/content-security-policy · https://nextjs.org/docs/app/guides/authentication · https://cheatsheetseries.owasp.org/
