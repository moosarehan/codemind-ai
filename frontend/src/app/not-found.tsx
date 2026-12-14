import Link from "next/link";
import { LogoMark } from "@/components/branding/Logo";

export default function NotFound() {
  return (
    <main id="main" className="cm-grid-bg grid min-h-dvh place-items-center px-6">
      <div className="text-center">
        <LogoMark size={56} className="mx-auto" />
        <p className="mt-6 font-mono text-sm text-violet-text">404</p>
        <h1 className="mt-2 text-2xl font-semibold">This page isn&apos;t in the index.</h1>
        <p className="mt-2 text-sm text-fg-2">The page does not exist, or you do not have access to it.</p>
        <Link href="/dashboard" className="mt-6 inline-block text-sm text-violet-text underline underline-offset-4">Go to the dashboard</Link>
      </div>
    </main>
  );
}
