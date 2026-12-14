"use client";
import { Dialog as D } from "radix-ui";
import { AnimatePresence, motion } from "motion/react";
import { ChevronRight, GitBranch, Menu as MenuIcon, Search, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import { Badge, Kbd, statusTone } from "@/components/ui/primitives";
import { NAV } from "@/config/nav";
import { useRepoContext, withRepo } from "@/hooks/use-repo-context";
import { shortSha, titleCase } from "@/lib/utils";
import { SidebarContent } from "./Sidebar";

export function Topbar({ onOpenPalette }: { onOpenPalette: () => void }) {
  const pathname = usePathname();
  const { repo, repoId } = useRepoContext();
  const [drawer, setDrawer] = useState(false);
  const section = NAV.find((n) => pathname === n.href || pathname.startsWith(`${n.href}/`));
  const job = repo?.latest_job;
  const indexing = job && ["QUEUED", "RUNNING"].includes(job.status);

  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-border bg-bg/80 px-3 backdrop-blur-xl md:px-4">
      <D.Root open={drawer} onOpenChange={setDrawer}>
        <D.Trigger asChild>
          <button className="grid size-9 place-items-center rounded-lg text-fg-2 hover:bg-surface-2 md:hidden" aria-label="Open navigation"><MenuIcon className="size-5" /></button>
        </D.Trigger>
        <AnimatePresence>
          {drawer && (
            <D.Portal forceMount>
              <D.Overlay asChild forceMount><motion.div className="fixed inset-0 z-50 bg-black/60" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} /></D.Overlay>
              <D.Content asChild forceMount>
                <motion.div className="fixed inset-y-0 left-0 z-50 w-[82vw] max-w-72 border-r border-border bg-bg-2" initial={{ x: "-100%" }} animate={{ x: 0 }} exit={{ x: "-100%" }} transition={{ duration: 0.28, ease: [0.16, 1, 0.3, 1] }}>
                  <D.Title className="sr-only">Navigation</D.Title>
                  <D.Description className="sr-only">Workspace navigation</D.Description>
                  <D.Close className="absolute right-2 top-3 z-10 grid size-8 place-items-center rounded-md text-muted hover:text-fg" aria-label="Close navigation"><X className="size-4" /></D.Close>
                  <SidebarContent collapsed={false} onNavigate={() => setDrawer(false)} />
                </motion.div>
              </D.Content>
            </D.Portal>
          )}
        </AnimatePresence>
      </D.Root>

      <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
        <ol className="flex min-w-0 items-center gap-1.5 text-sm">
          <li className="hidden text-muted sm:block"><Link href="/dashboard" className="hover:text-fg">CodeMind</Link></li>
          {section && <li className="hidden text-muted sm:block" aria-hidden><ChevronRight className="size-3.5" /></li>}
          {section && <li className="truncate font-medium text-fg" aria-current="page">{section.label}</li>}
          {repo && section?.needsRepo && (
            <>
              <li className="text-muted" aria-hidden><ChevronRight className="size-3.5" /></li>
              <li className="min-w-0">
                <Link href={withRepo("/explorer", repoId)} className="flex min-w-0 items-center gap-1.5 text-fg-2 hover:text-fg">
                  <span className="truncate">{repo.name}</span>
                  <span className="hidden items-center gap-1 font-mono text-2xs text-muted lg:inline-flex">
                    <GitBranch className="size-3" />{repo.branch ?? repo.source_kind}
                    <span aria-label="Indexed snapshot">· {repo.active_snapshot?.commit_sha ? shortSha(repo.active_snapshot.commit_sha, 8) : repo.active_snapshot ? `snapshot ${repo.active_snapshot.id.slice(0, 6)}` : "not indexed"}</span>
                  </span>
                </Link>
              </li>
            </>
          )}
        </ol>
      </nav>

      {repo && (
        <div className="hidden sm:block" aria-live="polite">
          {indexing ? <Badge tone="progress">Indexing {Math.round(job!.progress)}%</Badge>
            : <Badge tone={statusTone(repo.active_snapshot?.status ?? repo.status)}>{titleCase(repo.active_snapshot?.status ?? repo.status)}</Badge>}
        </div>
      )}

      <button onClick={onOpenPalette} className="flex h-9 items-center gap-2 rounded-lg border border-border bg-surface px-2.5 text-sm text-muted transition-colors hover:border-border-strong hover:text-fg" aria-label="Search and commands (Ctrl+K)">
        <Search className="size-4" />
        <span className="hidden lg:inline">Search files, symbols, chats…</span>
        <span className="hidden items-center gap-0.5 sm:flex"><Kbd>Ctrl</Kbd><Kbd>K</Kbd></span>
      </button>
    </header>
  );
}
