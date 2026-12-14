import Link from "next/link";
import { ArrowRight, BrainCircuit, Database, FileSearch, GitCommitHorizontal, History, Lock, Network, ShieldCheck } from "lucide-react";
import { Logo } from "@/components/branding/Logo";
import { Reveal } from "@/components/animations/Reveal";
import { NeuralCore } from "@/components/three/NeuralCore";
import { ProductDemo } from "@/features/landing/ProductDemo";
import { ReflectionExplorer } from "@/features/landing/ReflectionExplorer";

const FEATURES = [
  { icon: FileSearch, title: "Repository Intelligence", body: "Tree-sitter and Python AST parsing turn source into functions, classes, imports and routes with exact line ranges." },
  { icon: BrainCircuit, title: "Self-RAG Adaptive Retrieval", body: "General questions skip retrieval; repository questions trigger hybrid dense + BM25 search fused with RRF." },
  { icon: ShieldCheck, title: "Evidence-Backed Answers", body: "Every repository claim is cited. Citations open the exact file, snapshot and line range." },
  { icon: History, title: "Git History Analysis", body: "Commits, diffs, renames and linked issues are indexed, so “why did this change?” uses real history." },
  { icon: Network, title: "Dependency Visualization", body: "Callers, callees, related tests and impact analysis from a structured graph, not model guesses." },
  { icon: Database, title: "Persistent Conversations", body: "Threads are checkpointed with LangGraph’s SQLite saver and survive restarts. Resume any time." },
  { icon: GitCommitHorizontal, title: "Reflection and Evaluation", body: "Inspect every RETRIEVE, ISREL, ISSUP and ISUSE decision, and compare against baselines." },
  { icon: Lock, title: "Secure Repository Management", body: "Workspace isolation, secret redaction, safe archive extraction, and explicit consent before external processing." },
];

export default function LandingPage() {
  return (
    <div className="min-h-dvh overflow-x-hidden">
      <header className="sticky top-0 z-40 border-b border-border/60 bg-bg/70 backdrop-blur-xl">
        <nav className="mx-auto flex h-14 max-w-7xl items-center justify-between px-5" aria-label="Primary">
          <Link href="/" aria-label="CodeMind AI home" className="rounded-md"><Logo size={26} /></Link>
          <div className="hidden items-center gap-6 text-sm text-fg-2 md:flex">
            <a href="#how" className="hover:text-fg">How it works</a>
            <a href="#features" className="hover:text-fg">Features</a>
            <a href="#reflection" className="hover:text-fg">Self-RAG</a>
            <a href="#security" className="hover:text-fg">Security</a>
          </div>
          <div className="flex items-center gap-2">
            <Link href="/login" className="rounded-lg px-3 py-1.5 text-sm text-fg-2 hover:text-fg">Sign in</Link>
            <Link href="/register" className="rounded-lg bg-gradient-to-b from-[#7c3aed] to-[#4f46e5] px-3.5 py-1.5 text-sm font-medium text-white shadow-[0_0_0_1px_rgba(139,92,246,.5)]">Get started</Link>
          </div>
        </nav>
      </header>

      <main id="main">
        <section className="relative isolate">
          <div className="cm-grid-bg absolute inset-0 -z-10 [mask-image:radial-gradient(70%_60%_at_50%_40%,black,transparent)]" />
          <div className="absolute inset-0 -z-10 bg-[radial-gradient(45%_40%_at_70%_40%,rgba(139,92,246,0.22),transparent_70%),radial-gradient(35%_35%_at_30%_70%,rgba(34,211,238,0.10),transparent_70%)]" />
          <div className="mx-auto grid max-w-7xl items-center gap-6 px-5 pb-10 pt-14 lg:grid-cols-[1fr_1.1fr] lg:pt-20">
            <Reveal>
              <div className="inline-flex items-center gap-2 rounded-full border border-border bg-surface/70 px-3 py-1 text-xs text-fg-2">
                <span className="size-1.5 rounded-full bg-cyan" /> Self-reflective RAG for codebases
              </div>
              <h1 className="mt-5 text-4xl font-semibold leading-[1.05] tracking-[-0.035em] sm:text-5xl lg:text-6xl">
                Your entire codebase.<br /><span className="cm-gradient-text">Understood by AI.</span>
              </h1>
              <p className="mt-5 max-w-xl text-base leading-relaxed text-fg-2 sm:text-lg">
                Explore repositories, understand complex architectures, investigate Git history, visualize dependencies and receive
                evidence-backed answers through a self-reflective AI workflow.
              </p>
              <div className="mt-8 flex flex-wrap gap-3">
                <Link href="/register" className="inline-flex h-11 items-center gap-2 rounded-lg bg-gradient-to-b from-[#7c3aed] to-[#4f46e5] px-6 text-[15px] font-medium text-white shadow-[0_0_0_1px_rgba(139,92,246,.5),0_12px_32px_-10px_rgba(139,92,246,.7)]">
                  Get started <ArrowRight className="size-4" />
                </Link>
                <Link href="/login" className="inline-flex h-11 items-center rounded-lg border border-border bg-surface px-6 text-[15px] font-medium hover:border-border-strong">Sign in</Link>
              </div>
              <p className="mt-6 font-mono text-2xs text-muted">Understand every line. Trust every answer.</p>
            </Reveal>
            <div className="relative h-[380px] sm:h-[480px] lg:h-[600px]">
              <NeuralCore labels />
            </div>
          </div>
        </section>

        <section id="how" className="mx-auto max-w-7xl scroll-mt-20 px-5 py-20">
          <Reveal>
            <p className="text-2xs uppercase tracking-[0.18em] text-violet-text">Product walkthrough</p>
            <h2 className="mt-2 text-3xl font-semibold tracking-tight">From ZIP to cited answer</h2>
            <p className="mt-2 max-w-2xl text-fg-2">An illustrative run of the pipeline. Inside the app, every stage is driven by real backend events.</p>
          </Reveal>
          <div className="mt-10"><ProductDemo /></div>
        </section>

        <section id="features" className="mx-auto max-w-7xl scroll-mt-20 px-5 py-20">
          <Reveal>
            <p className="text-2xs uppercase tracking-[0.18em] text-violet-text">Capabilities</p>
            <h2 className="mt-2 text-3xl font-semibold tracking-tight">Built for evidence, not vibes</h2>
          </Reveal>
          <div className="mt-10 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {FEATURES.map((f, i) => (
              <Reveal key={f.title} delay={i * 0.04}>
                <div className="group h-full rounded-2xl border border-border bg-surface p-5 transition-colors hover:border-violet/50">
                  <div className="grid size-9 place-items-center rounded-lg border border-border bg-bg-2 text-violet-text transition-colors group-hover:text-cyan">
                    <f.icon className="size-4.5" aria-hidden />
                  </div>
                  <h3 className="mt-4 text-sm font-semibold">{f.title}</h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-fg-2">{f.body}</p>
                </div>
              </Reveal>
            ))}
          </div>
        </section>

        <section id="reflection" className="relative scroll-mt-20 border-y border-border bg-bg-2/60 py-20">
          <div className="mx-auto grid max-w-7xl gap-10 px-5 lg:grid-cols-2">
            <div>
              <Reveal>
                <p className="text-2xs uppercase tracking-[0.18em] text-violet-text">Self-RAG, made inspectable</p>
                <h2 className="mt-2 text-3xl font-semibold tracking-tight">Four reflection checkpoints</h2>
                <p className="mt-2 text-fg-2">
                  CodeMind is a prompt-based LangGraph workflow inspired by{" "}
                  <a className="text-violet-text underline underline-offset-2" href="https://arxiv.org/abs/2310.11511" target="_blank" rel="noopener noreferrer">Self-RAG (Asai et al.)</a>.
                  It does not use a model trained with reflection tokens.
                </p>
              </Reveal>
              <div className="mt-8"><ReflectionExplorer /></div>
            </div>
            <div className="relative h-[420px] overflow-hidden rounded-3xl border border-border bg-bg lg:h-auto">
              <NeuralCore story="selfrag" labels={false} caption />
            </div>
          </div>
        </section>

        <section id="security" className="mx-auto max-w-7xl scroll-mt-20 px-5 py-20">
          <Reveal>
            <h2 className="text-3xl font-semibold tracking-tight">Your code, handled carefully</h2>
            <ul className="mt-6 grid gap-3 text-sm text-fg-2 md:grid-cols-2">
              <li className="rounded-xl border border-border bg-surface p-4">Answers are generated by NVIDIA-hosted models. Repository content is sent to the configured NVIDIA service only after you explicitly authorize it.</li>
              <li className="rounded-xl border border-border bg-surface p-4">Detected secrets are redacted before embedding and generation. Detection is best-effort and cannot catch every secret.</li>
              <li className="rounded-xl border border-border bg-surface p-4">Uploaded code is never executed. Archives are checked for path traversal, unsafe symlinks and size limits.</li>
              <li className="rounded-xl border border-border bg-surface p-4">Sessions live in an HttpOnly cookie; every workspace, repository, thread and cited file is authorized by the backend.</li>
            </ul>
          </Reveal>
        </section>
      </main>

      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-7xl flex-col gap-6 px-5 py-10 md:flex-row md:items-start md:justify-between">
          <div>
            <Logo size={24} />
            <p className="mt-2 max-w-xs text-xs text-muted">Understand every line. Trust every answer.</p>
          </div>
          <nav aria-label="Footer" className="grid grid-cols-2 gap-x-10 gap-y-2 text-sm text-fg-2 sm:grid-cols-3">
            <a href="#how" className="hover:text-fg">Documentation</a>
            <a href="#security" className="hover:text-fg">Privacy</a>
            <a href="#security" className="hover:text-fg">Security</a>
            <a href="https://arxiv.org/abs/2310.11511" target="_blank" rel="noopener noreferrer" className="hover:text-fg">Self-RAG paper</a>
            <Link href="/login" className="hover:text-fg">Sign in</Link>
          </nav>
        </div>
        <p className="border-t border-border py-4 text-center text-2xs text-muted">CodeMind AI · local, self-hosted project. No usage statistics or endorsements are claimed.</p>
      </footer>
    </div>
  );
}
