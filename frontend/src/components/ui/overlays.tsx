"use client";
import { Dialog as D, DropdownMenu as DM, Tabs as T, Tooltip as TT } from "radix-ui";
import { AnimatePresence, motion } from "motion/react";
import { X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/primitives";
import { motionTokens } from "@/config/motion";
import { cn, errorMessageSafe } from "@/components/ui/util";

/* Dialog: Radix provides focus trapping, Escape handling, aria-modal and focus return. */
export function Dialog({ open, onOpenChange, title, description, children, className, wide }:
  { open: boolean; onOpenChange: (o: boolean) => void; title: string; description?: ReactNode; children: ReactNode; className?: string; wide?: boolean }) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <D.Portal forceMount>
            <D.Overlay asChild forceMount>
              <motion.div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
                transition={{ duration: motionTokens.component }} />
            </D.Overlay>
            <D.Content asChild forceMount>
              <motion.div
                className={cn("cm-glass fixed left-1/2 top-1/2 z-50 w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-border p-5 shadow-2xl", wide ? "max-w-2xl" : "max-w-md", className)}
                initial={{ opacity: 0, scale: 0.96, y: 8 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={{ opacity: 0, scale: 0.97 }}
                transition={{ duration: motionTokens.component, ease: motionTokens.ease }}>
                <div className="mb-3 flex items-start justify-between gap-4">
                  <div>
                    <D.Title className="text-base font-semibold text-fg">{title}</D.Title>
                    {description ? <D.Description className="mt-1 text-sm text-fg-2">{description}</D.Description> : <D.Description className="sr-only">{title}</D.Description>}
                  </div>
                  <D.Close asChild>
                    <Button variant="ghost" size="icon-sm" aria-label="Close dialog"><X className="size-4" /></Button>
                  </D.Close>
                </div>
                {children}
              </motion.div>
            </D.Content>
          </D.Portal>
        )}
      </AnimatePresence>
    </D.Root>
  );
}

/** Destructive confirmation. Success is reported only after the awaited backend call resolves. */
export function ConfirmDialog({ open, onOpenChange, title, description, confirmLabel = "Delete", onConfirm, typeToConfirm }:
  { open: boolean; onOpenChange: (o: boolean) => void; title: string; description: ReactNode; confirmLabel?: string; onConfirm: () => Promise<void>; typeToConfirm?: string }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [typed, setTyped] = useState("");
  const blocked = !!typeToConfirm && typed !== typeToConfirm;
  return (
    <Dialog open={open} onOpenChange={(o) => { if (!busy) { onOpenChange(o); setErr(null); setTyped(""); } }} title={title} description={description}>
      {typeToConfirm && (
        <div className="mb-3">
          <Label htmlFor="confirm-type">Type <span className="font-mono text-fg">{typeToConfirm}</span> to confirm</Label>
          <Input id="confirm-type" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
        </div>
      )}
      {err && <p role="alert" className="mb-3 text-sm text-danger-text">{err}</p>}
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={busy}>Cancel</Button>
        <Button variant="danger" loading={busy} disabled={blocked} onClick={async () => {
          setBusy(true);
          setErr(null);
          try {
            await onConfirm();
            onOpenChange(false);
            setTyped("");
          } catch (e) {
            setErr(errorMessageSafe(e));
          } finally {
            setBusy(false);
          }
        }}>{confirmLabel}</Button>
      </div>
    </Dialog>
  );
}

export function Tooltip({ content, children, side = "top" }: { content: ReactNode; children: ReactNode; side?: "top" | "right" | "bottom" | "left" }) {
  return (
    <TT.Root delayDuration={250}>
      <TT.Trigger asChild>{children}</TT.Trigger>
      <TT.Portal>
        <TT.Content side={side} sideOffset={6} className="z-[60] max-w-xs rounded-md border border-border bg-surface px-2 py-1 text-xs text-fg shadow-lg">
          {content}
        </TT.Content>
      </TT.Portal>
    </TT.Root>
  );
}

export const TooltipProvider = TT.Provider;

export function Tabs({ value, onValueChange, tabs, children, className, label }:
  { value: string; onValueChange: (v: string) => void; tabs: { value: string; label: ReactNode }[]; children: ReactNode; className?: string; label: string }) {
  return (
    <T.Root value={value} onValueChange={onValueChange} className={className}>
      <T.List aria-label={label} className="relative flex gap-1 rounded-lg border border-border bg-bg-2 p-1">
        {tabs.map((t) => (
          <T.Trigger key={t.value} value={t.value}
            className="relative rounded-md px-3 py-1 text-xs font-medium text-fg-2 transition-colors hover:text-fg data-[state=active]:text-fg">
            {value === t.value && (
              <motion.span layoutId={`tab-${label}`} className="absolute inset-0 rounded-md border border-border-strong bg-surface"
                transition={{ duration: motionTokens.component, ease: motionTokens.ease }} />
            )}
            <span className="relative">{t.label}</span>
          </T.Trigger>
        ))}
      </T.List>
      {children}
    </T.Root>
  );
}
export const TabsContent = T.Content;

export const Menu = DM.Root;
export const MenuTrigger = DM.Trigger;
export function MenuContent({ children, align = "end" }: { children: ReactNode; align?: "start" | "end" | "center" }) {
  return (
    <DM.Portal>
      <DM.Content align={align} sideOffset={6} className="z-[60] min-w-48 rounded-xl border border-border bg-surface p-1 shadow-2xl data-[state=open]:animate-in">
        {children}
      </DM.Content>
    </DM.Portal>
  );
}
export function MenuItem({ children, onSelect, danger }: { children: ReactNode; onSelect?: () => void; danger?: boolean }) {
  return (
    <DM.Item onSelect={onSelect}
      className={cn("flex cursor-default select-none items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm outline-none data-[highlighted]:bg-surface-2",
        danger ? "text-danger-text" : "text-fg")}>
      {children}
    </DM.Item>
  );
}
export const MenuSeparator = () => <DM.Separator className="my-1 h-px bg-border" />;
export const MenuLabel = ({ children }: { children: ReactNode }) => <DM.Label className="px-2.5 py-1 text-2xs uppercase tracking-wider text-muted">{children}</DM.Label>;

/** Segmented control for switching a view (not tab panels): an ARIA radiogroup with arrow-key support. */
export function Segmented({ value, onValueChange, options, label }: { value: string; onValueChange: (v: string) => void; options: { value: string; label: ReactNode }[]; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex gap-1 rounded-lg border border-border bg-bg-2 p-1"
      onKeyDown={(e) => {
        const i = options.findIndex((o) => o.value === value);
        if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); onValueChange(options[(i + 1) % options.length].value); }
        if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); onValueChange(options[(i + options.length - 1) % options.length].value); }
      }}>
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={value === o.value} tabIndex={value === o.value ? 0 : -1} onClick={() => onValueChange(o.value)}
          className={cn("relative rounded-md px-3 py-1 text-xs font-medium transition-colors", value === o.value ? "text-fg" : "text-fg-2 hover:text-fg")}>
          {value === o.value && <motion.span layoutId={`seg-${label}`} className="absolute inset-0 rounded-md border border-border-strong bg-surface" transition={{ duration: motionTokens.component, ease: motionTokens.ease }} />}
          <span className="relative">{o.label}</span>
        </button>
      ))}
    </div>
  );
}
