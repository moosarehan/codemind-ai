import { Suspense } from "react";
import { AppShell } from "@/components/layout/AppShell";

// Every workspace page shows private, per-user data: render dynamically and never cache publicly.
export const dynamic = "force-dynamic";

export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense>
      <AppShell>{children}</AppShell>
    </Suspense>
  );
}
