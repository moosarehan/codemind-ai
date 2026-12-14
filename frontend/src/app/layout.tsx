import type { Metadata, Viewport } from "next";
import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import { headers } from "next/headers";
import { AppProviders } from "@/providers/AppProviders";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "CodeMind AI — Understand every line. Trust every answer.", template: "%s · CodeMind AI" },
  description: "Self-reflective, evidence-backed codebase intelligence: repository exploration, Git history, dependency analysis and cited answers.",
  robots: { index: false, follow: false },
};

export const viewport: Viewport = {
  themeColor: [{ media: "(prefers-color-scheme: dark)", color: "#080B12" }, { media: "(prefers-color-scheme: light)", color: "#F7F8FB" }],
  colorScheme: "dark light",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Per-request CSP nonce created in src/proxy.ts; forwarded to next-themes' inline theme script.
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable} dark`} suppressHydrationWarning>
      <body className="min-h-dvh bg-bg font-sans text-fg">
        <a href="#main" className="sr-only z-[100] rounded-md bg-violet px-3 py-2 text-white focus:not-sr-only focus:fixed focus:left-3 focus:top-3">
          Skip to content
        </a>
        <AppProviders nonce={nonce}>{children}</AppProviders>
      </body>
    </html>
  );
}
