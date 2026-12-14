"use client";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { LogoMark } from "@/components/branding/Logo";
import { useMe } from "@/features/auth/use-auth";
import { useRepoContext, withRepo } from "@/hooks/use-repo-context";
import { CommandPalette } from "./CommandPalette";
import { Sidebar } from "./Sidebar";
import { Topbar } from "./Topbar";

/** Keyboard shortcuts: Ctrl/Cmd+K palette, "g d/r/c/e/h" go-to sequences (ignored while typing). */
function useShortcuts(openPalette: () => void) {
  const router = useRouter();
  const { repoId } = useRepoContext();
  const pending = useRef<number | null>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openPalette();
        return;
      }
      const t = e.target as HTMLElement | null;
      if (t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName) || t.closest(".monaco-editor"))) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key === "g") {
        pending.current = window.setTimeout(() => (pending.current = null), 900);
        return;
      }
      if (pending.current) {
        const map: Record<string, string> = { d: "/dashboard", r: "/repositories", c: withRepo("/chat", repoId), e: withRepo("/explorer", repoId), h: withRepo("/git-history", repoId), s: "/settings" };
        const dest = map[e.key];
        window.clearTimeout(pending.current);
        pending.current = null;
        if (dest) router.push(dest);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [openPalette, repoId, router]);
}

export function AppShell({ children }: { children: ReactNode }) {
  const me = useMe();
  const pathname = usePathname();
  const [palette, setPalette] = useState(false);
  useShortcuts(() => setPalette(true));

  // The shell renders immediately (src/proxy.ts already requires a session cookie for these routes), so page
  // content and data requests start in parallel with /api/auth/me instead of waiting for it. An invalid session
  // still ends at /login: any 401 triggers the global SessionWatcher, which clears cached data and redirects.
  if (me.isError && !me.data) {
    return (
      <div className="grid min-h-dvh place-items-center" role="status" aria-live="polite">
        <div className="flex flex-col items-center gap-3 text-sm text-muted">
          <LogoMark size={44} />
          Checking your session…
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-dvh overflow-hidden">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar onOpenPalette={() => setPalette(true)} />
        <main id="main" key={pathname} className="min-h-0 flex-1 overflow-auto">
          {children}
        </main>
      </div>
      <CommandPalette open={palette} onOpenChange={setPalette} />
    </div>
  );
}
