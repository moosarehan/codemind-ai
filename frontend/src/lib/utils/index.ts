import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export const cn = (...inputs: ClassValue[]) => twMerge(clsx(inputs));

export const shortSha = (sha?: string | null, n = 10) => (sha ? sha.slice(0, n) : "—");

/** FastAPI returns naive UTC timestamps ("2026-12-14T10:00:00"); treat a missing zone as UTC, not local time. */
export function parseDate(s: string) {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? s : `${s}Z`);
}

export function fmtDate(s?: string | null) {
  if (!s) return "—";
  const d = parseDate(s);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function relTime(s?: string | null) {
  if (!s) return "—";
  const diff = (Date.now() - parseDate(s).getTime()) / 1000;
  if (Number.isNaN(diff)) return "—";
  const units: [number, Intl.RelativeTimeFormatUnit][] = [[60, "second"], [60, "minute"], [24, "hour"], [30, "day"], [12, "month"], [Infinity, "year"]];
  let v = diff;
  for (const [step, unit] of units) {
    if (Math.abs(v) < step) return new Intl.RelativeTimeFormat(undefined, { numeric: "auto" }).format(-Math.round(v), unit);
    v /= step;
  }
  return "—";
}

export function fmtBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 ** 2).toFixed(1)} MB`;
}

export const fmtNum = (n?: number | null) => (n == null ? "—" : new Intl.NumberFormat().format(n));
export const fmtMs = (ms?: number | null) => (ms == null ? "—" : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`);
export const titleCase = (s: string) => s.toLowerCase().replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
