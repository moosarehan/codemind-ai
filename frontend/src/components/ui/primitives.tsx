"use client";
import { forwardRef, type HTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { AlertTriangle, CheckCircle2, CircleDashed, Info, Loader2, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(({ className, ...p }, ref) => (
  <input ref={ref} className={cn("h-9 w-full rounded-lg border border-border bg-input px-3 text-sm text-fg placeholder:text-muted transition-colors duration-150 hover:border-border-strong focus:border-violet focus:outline-none focus:ring-2 focus:ring-violet/25 disabled:opacity-50 aria-[invalid=true]:border-danger", className)} {...p} />
));
Input.displayName = "Input";

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(({ className, ...p }, ref) => (
  <textarea ref={ref} className={cn("w-full rounded-lg border border-border bg-input px-3 py-2 text-sm text-fg placeholder:text-muted transition-colors focus:border-violet focus:outline-none focus:ring-2 focus:ring-violet/25 disabled:opacity-50", className)} {...p} />
));
Textarea.displayName = "Textarea";

export const NativeSelect = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(({ className, ...p }, ref) => (
  <select ref={ref} className={cn("h-9 w-full rounded-lg border border-border bg-input px-2.5 text-sm text-fg focus:border-violet focus:outline-none focus:ring-2 focus:ring-violet/25 disabled:opacity-50", className)} {...p} />
));
NativeSelect.displayName = "NativeSelect";

export function Label({ children, htmlFor, className }: { children: ReactNode; htmlFor?: string; className?: string }) {
  return <label htmlFor={htmlFor} className={cn("mb-1.5 block text-xs font-medium text-fg-2", className)}>{children}</label>;
}

export function Card({ className, ...p }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("cm-hairline rounded-[var(--radius-card)] border border-border bg-surface", className)} {...p} />;
}

export function CardHeader({ title, description, action, className }: { title: ReactNode; description?: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex items-start justify-between gap-3 border-b border-border px-4 py-3", className)}>
      <div className="min-w-0">
        <h2 className="text-sm font-semibold text-fg">{title}</h2>
        {description && <p className="mt-0.5 text-xs text-muted">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function Kbd({ children, className }: { children: ReactNode; className?: string }) {
  return <kbd className={cn("inline-flex h-5 min-w-5 items-center justify-center rounded border border-border bg-surface-2 px-1 font-mono text-[10px] text-fg-2", className)}>{children}</kbd>;
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("cm-skeleton rounded-md", className)} />;
}

export type Tone = "success" | "warning" | "danger" | "info" | "neutral" | "violet" | "progress";

const toneClass: Record<Tone, string> = {
  success: "border-success/30 bg-success/10 text-success-text",
  warning: "border-warning/30 bg-warning/10 text-warning-text",
  danger: "border-danger/30 bg-danger/10 text-danger-text",
  info: "border-cyan/30 bg-cyan/10 text-cyan",
  violet: "border-violet/30 bg-violet/10 text-violet-text",
  neutral: "border-border bg-surface-2 text-fg-2",
  progress: "border-violet/30 bg-violet/10 text-violet-text",
};
const toneIcon: Record<Tone, ReactNode> = {
  success: <CheckCircle2 className="size-3" aria-hidden />,
  warning: <AlertTriangle className="size-3" aria-hidden />,
  danger: <XCircle className="size-3" aria-hidden />,
  info: <Info className="size-3" aria-hidden />,
  violet: <CircleDashed className="size-3" aria-hidden />,
  neutral: null,
  progress: <Loader2 className="size-3 animate-spin" aria-hidden />,
};

/** Status badge: always icon + text, never colour alone (WCAG 1.4.1). */
export function Badge({ tone = "neutral", children, className, icon = true }: { tone?: Tone; children: ReactNode; className?: string; icon?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-2xs font-medium", toneClass[tone], className)}>
      {icon && toneIcon[tone]}
      {children}
    </span>
  );
}

export function statusTone(s?: string | null): Tone {
  const v = (s ?? "").toUpperCase();
  if (["READY", "SUCCEEDED", "COMPLETE", "FULLY_SUPPORTED", "RELEVANT", "SUFFICIENT", "SUPPORTED", "ANSWERED", "OK", "RESOLVED"].includes(v)) return "success";
  if (["FAILED", "ERROR", "UNSUPPORTED", "IRRELEVANT", "INSUFFICIENT", "CONTRADICTED", "CANCELLED"].includes(v)) return "danger";
  if (["RUNNING", "QUEUED", "INDEXING", "PENDING", "STAGING"].includes(v)) return "progress";
  if (["PARTIALLY_SUPPORTED", "PARTIALLY_RELEVANT", "PARTIAL", "POSSIBLE", "INSUFFICIENT_EVIDENCE"].includes(v)) return "warning";
  return "neutral";
}

export function Progress({ value, label, indeterminate }: { value?: number | null; label: string; indeterminate?: boolean }) {
  const v = Math.max(0, Math.min(100, value ?? 0));
  return (
    <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={indeterminate ? undefined : Math.round(v)}
      className="relative h-1.5 w-full overflow-hidden rounded-full bg-surface-2">
      {indeterminate ? (
        <div className="absolute inset-y-0 w-1/3 animate-[shimmer_1.4s_linear_infinite] rounded-full bg-gradient-to-r from-transparent via-violet to-transparent" style={{ backgroundSize: "200% 100%" }} />
      ) : (
        <div className="h-full rounded-full bg-gradient-to-r from-violet to-cyan transition-[width] duration-500" style={{ width: `${v}%` }} />
      )}
    </div>
  );
}

export function EmptyState({ icon, title, description, action, className }: { icon?: ReactNode; title: string; description?: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-3 rounded-[var(--radius-card)] border border-dashed border-border px-6 py-12 text-center", className)}>
      {icon && <div className="grid size-11 place-items-center rounded-xl border border-border bg-surface-2 text-violet-text">{icon}</div>}
      <div>
        <p className="text-sm font-medium text-fg">{title}</p>
        {description && <p className="mx-auto mt-1 max-w-md text-xs text-muted">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function ErrorNote({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div role="alert" className={cn("flex items-start gap-2 rounded-lg border border-danger/30 bg-danger/10 px-3 py-2 text-sm text-danger-text", className)}>
      <XCircle className="mt-0.5 size-4 shrink-0" aria-hidden /> <div className="min-w-0">{children}</div>
    </div>
  );
}

export function Notice({ tone = "info", children, className }: { tone?: "info" | "warning"; children: ReactNode; className?: string }) {
  return (
    <div className={cn("flex items-start gap-2 rounded-lg border px-3 py-2 text-xs", tone === "warning" ? "border-warning/30 bg-warning/10 text-warning-text" : "border-cyan/25 bg-cyan/5 text-fg-2", className)}>
      {tone === "warning" ? <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden /> : <Info className="mt-0.5 size-3.5 shrink-0 text-cyan" aria-hidden />}
      <div className="min-w-0">{children}</div>
    </div>
  );
}

export function PageHeader({ title, description, actions, eyebrow }: { title: ReactNode; description?: ReactNode; actions?: ReactNode; eyebrow?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {eyebrow && <div className="mb-1 text-2xs font-medium uppercase tracking-[0.14em] text-violet-text">{eyebrow}</div>}
        <h1 className="text-xl font-semibold tracking-tight text-fg md:text-2xl">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm text-fg-2">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Stat({ label, value, hint, icon }: { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="rounded-xl border border-border bg-surface-2/50 p-3">
      <div className="flex items-center gap-1.5 text-2xs uppercase tracking-wider text-muted">{icon}{label}</div>
      <div className="mt-1 text-lg font-semibold tabular-nums text-fg">{value}</div>
      {hint && <div className="mt-0.5 text-2xs text-muted">{hint}</div>}
    </div>
  );
}
