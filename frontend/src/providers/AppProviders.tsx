"use client";
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { ThemeProvider } from "next-themes";
import { useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { Toaster } from "sonner";
import { TooltipProvider } from "@/components/ui/overlays";
import { ApiError, onUnauthorized } from "@/lib/api/client";
import { useUiStore } from "@/stores/ui-store";

function makeClient() {
  return new QueryClient({
    queryCache: new QueryCache(),
    mutationCache: new MutationCache(),
    defaultOptions: {
      queries: {
        staleTime: 15_000,
        refetchOnWindowFocus: false,
        // Never retry auth/permission/not-found errors; retry other GETs once.
        retry: (count, err) => !(err instanceof ApiError && [401, 403, 404, 422].includes(err.status)) && count < 1,
        // Private data stays in memory only (no persistence plugin), and is dropped on logout.
        gcTime: 5 * 60_000,
      },
      mutations: { retry: false },
    },
  });
}

function MotionPreference({ children }: { children: ReactNode }) {
  const motion = useUiStore((s) => s.motion);
  useEffect(() => {
    document.documentElement.dataset.motion = motion === "reduced" ? "reduced" : motion === "full" ? "full" : "system";
  }, [motion]);
  return <MotionConfig reducedMotion={motion === "reduced" ? "always" : motion === "full" ? "never" : "user"}>{children}</MotionConfig>;
}

function SessionWatcher({ client }: { client: QueryClient }) {
  const router = useRouter();
  useEffect(
    () =>
      onUnauthorized(() => {
        client.clear();
        const here = window.location.pathname + window.location.search;
        if (!here.startsWith("/login") && !here.startsWith("/register") && here !== "/") {
          router.replace(`/login?next=${encodeURIComponent(here)}&expired=1`);
        }
      }),
    [client, router],
  );
  return null;
}

export function AppProviders({ children, nonce }: { children: ReactNode; nonce?: string }) {
  const [client] = useState(makeClient);
  return (
    <ThemeProvider attribute="class" defaultTheme="dark" enableSystem themes={["dark", "light"]} nonce={nonce} disableTransitionOnChange>
      <QueryClientProvider client={client}>
        <SessionWatcher client={client} />
        <MotionPreference>
          <TooltipProvider>
            {children}
            <Toaster theme="system" position="bottom-right" toastOptions={{ className: "!bg-surface !border-border !text-fg" }} />
          </TooltipProvider>
        </MotionPreference>
      </QueryClientProvider>
    </ThemeProvider>
  );
}
