"use client";
import { CanvasTexture, SRGBColorSpace } from "three";

/** Procedural textures drawn on a canvas at runtime: no downloaded images, fonts or CDN requests. */
const cache = new Map<string, CanvasTexture>();

export function glyphTexture(glyph: string, color = "#c4b5fd"): CanvasTexture {
  const key = `g:${glyph}:${color}`;
  const hit = cache.get(key);
  if (hit) return hit;
  const c = document.createElement("canvas");
  c.width = 128;
  c.height = 128;
  const ctx = c.getContext("2d")!;
  ctx.font = "600 64px ui-monospace, Consolas, 'Cascadia Code', monospace";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.shadowColor = color;
  ctx.shadowBlur = 18;
  ctx.fillStyle = color;
  ctx.fillText(glyph, 64, 68);
  const tex = new CanvasTexture(c);
  tex.colorSpace = SRGBColorSpace;
  cache.set(key, tex);
  return tex;
}

/** An abstract "file card": a title bar and indented code-like bars (no real or readable code). */
export function fragmentTexture(seed: number): CanvasTexture {
  const key = `f:${seed}`;
  const hit = cache.get(key);
  if (hit) return hit;
  const c = document.createElement("canvas");
  c.width = 256;
  c.height = 320;
  const ctx = c.getContext("2d")!;
  const r = (n: number) => (Math.sin(seed * 999 + n * 77.7) + 1) / 2;
  ctx.fillStyle = "rgba(13,17,28,0.92)";
  roundRect(ctx, 4, 4, 248, 312, 18);
  ctx.fill();
  ctx.strokeStyle = "rgba(139,92,246,0.55)";
  ctx.lineWidth = 3;
  ctx.stroke();
  ctx.fillStyle = "rgba(34,211,238,0.85)";
  roundRect(ctx, 22, 24, 90, 12, 6);
  ctx.fill();
  const palette = ["rgba(196,181,253,0.8)", "rgba(103,232,249,0.75)", "rgba(165,180,252,0.7)", "rgba(148,163,184,0.5)"];
  for (let i = 0; i < 13; i++) {
    const indent = [0, 0, 18, 18, 36][Math.floor(r(i) * 5)];
    const w = 40 + r(i + 20) * 150;
    ctx.fillStyle = palette[Math.floor(r(i + 40) * palette.length)];
    roundRect(ctx, 22 + indent, 60 + i * 19, Math.min(w, 210 - indent), 8, 4);
    ctx.fill();
  }
  const tex = new CanvasTexture(c);
  tex.colorSpace = SRGBColorSpace;
  cache.set(key, tex);
  return tex;
}

export function dotTexture(): CanvasTexture {
  const hit = cache.get("dot");
  if (hit) return hit;
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const ctx = c.getContext("2d")!;
  const g = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, "rgba(255,255,255,1)");
  g.addColorStop(0.25, "rgba(255,255,255,0.7)");
  g.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 64, 64);
  const tex = new CanvasTexture(c);
  cache.set("dot", tex);
  return tex;
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}
