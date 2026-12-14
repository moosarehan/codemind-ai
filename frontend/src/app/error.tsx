"use client";
import { useEffect } from "react";
import { RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";

export default function GlobalRouteError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    // Log only a digest reference; never repository content.
    console.error("Route error", error.digest ?? error.name);
  }, [error]);
  return (
    <main id="main" className="grid min-h-[60vh] place-items-center px-6">
      <div role="alert" className="max-w-md text-center">
        <h1 className="text-lg font-semibold">Something went wrong rendering this page.</h1>
        <p className="mt-2 text-sm text-fg-2">The error was contained to this view. You can retry; no action was taken on your behalf.</p>
        {error.digest && <p className="mt-2 font-mono text-2xs text-muted">ref {error.digest}</p>}
        <Button className="mt-5" variant="secondary" onClick={reset}><RotateCcw className="size-4" /> Try again</Button>
      </div>
    </main>
  );
}
