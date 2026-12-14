"use client";
import { useQuery } from "@tanstack/react-query";
import dynamic from "next/dynamic";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useDeferredValue, useMemo, useState } from "react";
import { ArrowLeft, Box, Network, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/overlays";
import { Badge, ErrorNote, Input, Label, NativeSelect, Notice, Skeleton } from "@/components/ui/primitives";
import { useSceneSupport } from "@/components/three/support";
import { DependencyGraph, RESOLUTION, TYPE_STYLE, type DepEdge, type DepNode } from "@/features/dependencies/DependencyGraph";
import { RequireRepo } from "@/features/repositories/RequireRepo";
import { withRepo } from "@/hooks/use-repo-context";
import { endpoints, qk } from "@/lib/api/endpoints";
import { cn } from "@/lib/utils";
import type { Repository } from "@/types/api";

const Scene3D = dynamic(() => import("@/components/three/DependencyScene").then((m) => m.DependencyScene), { ssr: false, loading: () => <Skeleton className="h-full" /> });
const REL_TYPES = ["IMPORTS", "CALLS", "INHERITS", "IMPLEMENTS", "DEFINES", "REFERENCES", "TESTS", "USES_MODEL", "EXPOSES_ROUTE"];
const MAX_NODES = 160;

function Deps({ repo }: { repo: Repository }) {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const symbol = params.get("symbol");
  const [q, setQ] = useState("");
  const dq = useDeferredValue(q.trim());
  const [depth, setDepth] = useState(1);
  const [view, setView] = useState("2d");
  const [rels, setRels] = useState<Set<string>>(new Set(REL_TYPES));
  const [statuses, setStatuses] = useState<Set<string>>(new Set(Object.keys(RESOLUTION)));
  const [lost, setLost] = useState(false);
  const { webgl, reduced } = useSceneSupport();
  const search = useQuery({ queryKey: qk.symbols(repo.id, dq), queryFn: () => endpoints.symbols(repo.id, dq, 20), enabled: dq.length >= 2 });
  const graph = useQuery({ queryKey: qk.deps(repo.id, symbol, depth), queryFn: () => endpoints.deps(repo.id, symbol, depth) });
  const d = graph.data;

  const select = (id: string | null) => {
    const n = new URLSearchParams(params);
    if (id) n.set("symbol", id); else n.delete("symbol");
    router.push(`${pathname}?${n}`);
  };
  const toggle = (set: Set<string>, v: string, fn: (s: Set<string>) => void) => { const n = new Set(set); n.has(v) ? n.delete(v) : n.add(v); fn(n); };

  const { nodes, edges, capped } = useMemo(() => {
    const all: DepNode[] = d?.nodes ?? [];
    const e: DepEdge[] = (d?.edges ?? []).filter((x: DepEdge) => rels.has(x.relationship_type) && statuses.has(x.resolution_status));
    const capped = all.length > MAX_NODES;
    const keep = new Set(all.slice(0, MAX_NODES).map((n) => n.id));
    if (symbol) keep.add(symbol);
    return { nodes: all.filter((n) => keep.has(n.id)), edges: e.filter((x) => keep.has(x.source_symbol_id) && keep.has(x.target_symbol_id)), capped };
  }, [d, rels, statuses, symbol]);

  return (
    <div className="flex h-full flex-col lg:flex-row">
      <aside className="max-h-[45vh] shrink-0 space-y-4 overflow-auto border-b border-border p-3 text-xs lg:max-h-none lg:w-80 lg:border-b-0 lg:border-r" aria-label="Dependency controls">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
          <Input aria-label="Search symbols" placeholder="Search function, class, route…" className="h-8 pl-8 text-xs" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        {dq.length >= 2 && (
          <ul className="max-h-48 overflow-auto rounded-lg border border-border">
            {search.data?.items.map((s) => (
              <li key={s.id}><button onClick={() => { select(s.id); setQ(""); }} className="w-full truncate px-2.5 py-1.5 text-left hover:bg-surface-2">
                <span className="text-muted">{s.symbol_type}</span> <span className="text-violet-text">{s.name}</span> <span className="text-muted">{s.file_path}</span></button></li>
            ))}
            {search.data?.items.length === 0 && <li className="px-2.5 py-1.5 text-muted">No symbols</li>}
          </ul>
        )}
        {symbol && <Button variant="ghost" size="sm" onClick={() => select(null)}><ArrowLeft className="size-3.5" /> Module overview</Button>}

        <div className="grid grid-cols-2 gap-2">
          <div><Label htmlFor="depth">Depth</Label><NativeSelect id="depth" className="h-8 text-xs" value={depth} onChange={(e) => setDepth(Number(e.target.value))} disabled={!symbol}>{[1, 2, 3].map((x) => <option key={x}>{x}</option>)}</NativeSelect></div>
          <div><Label>View</Label><Segmented label="Graph view" value={view} onValueChange={setView} options={[{ value: "2d", label: "2D" }, { value: "3d", label: "3D" }]} /></div>
        </div>
        <fieldset>
          <legend className="mb-1 font-medium text-fg-2">Relationship types</legend>
          <div className="flex flex-wrap gap-1">
            {REL_TYPES.map((r) => (
              <button key={r} aria-pressed={rels.has(r)} onClick={() => toggle(rels, r, setRels)}
                className={cn("rounded-md border px-1.5 py-0.5 font-mono text-[10px]", rels.has(r) ? "border-violet/50 bg-violet/10 text-fg" : "border-border text-muted line-through")}>{r}</button>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="mb-1 font-medium text-fg-2">Resolution</legend>
          {Object.entries(RESOLUTION).map(([k, v]) => (
            <label key={k} className="flex items-center gap-2 py-0.5">
              <input type="checkbox" checked={statuses.has(k)} onChange={() => toggle(statuses, k, setStatuses)} />
              <svg width="26" height="6" aria-hidden><line x1="0" y1="3" x2="26" y2="3" stroke={v.color} strokeWidth="2" strokeDasharray={v.dash} /></svg> {v.label}
            </label>
          ))}
        </fieldset>
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(TYPE_STYLE).map(([k, t]) => <span key={k} className="inline-flex items-center gap-1 text-[10px] text-fg-2"><t.icon className="size-3" style={{ color: t.color }} aria-hidden />{t.label}</span>)}
        </div>

        {d?.mode === "symbol" && (
          <div className="space-y-3 border-t border-border pt-3">
            <div>
              <div className="font-semibold text-fg">{d.symbol.qualified_name}</div>
              <Link className="text-violet-text hover:underline" href={withRepo("/explorer", repo.id, { path: d.symbol.file_path, start: d.symbol.start_line, end: d.symbol.end_line })}>
                {d.symbol.file_path}:{d.symbol.start_line}–{d.symbol.end_line}</Link>
              {d.symbol.signature && <pre className="mt-1 overflow-x-auto rounded bg-bg-2 p-1.5 font-mono text-[10px]">{d.symbol.signature}</pre>}
            </div>
            {[["Callers", d.callers.map((c: any) => ({ id: c.sid, text: c.symbol?.qualified_name ?? "?", status: c.status, rel: c.rel }))],
              ["Callees", d.callees.map((c: any) => ({ id: c.sid, text: c.symbol?.qualified_name ?? c.target_name, status: c.status, rel: c.rel }))]].map(([title, items]) => (
              <section key={title as string}>
                <h3 className="mb-1 font-semibold text-fg">{title as string} ({(items as any[]).length})</h3>
                {!(items as any[]).length && <p className="text-muted">none</p>}
                {(items as any[]).map((it, i) => (
                  <button key={i} disabled={!it.id} onClick={() => it.id && select(it.id)} className="flex w-full items-center gap-1.5 truncate py-0.5 text-left hover:text-fg disabled:cursor-default">
                    <Badge tone={it.status === "RESOLVED" ? "success" : it.status === "POSSIBLE" ? "warning" : "danger"} icon={false}>{it.status === "RESOLVED" ? "confirmed" : it.status.toLowerCase()}</Badge>
                    <span className="truncate text-fg-2">{it.text}</span><span className="ml-auto shrink-0 font-mono text-[9px] text-muted">{it.rel}</span>
                  </button>
                ))}
              </section>
            ))}
            <section>
              <h3 className="mb-1 font-semibold text-fg">Related tests ({d.tests.length})</h3>
              {d.tests.map((t: any) => <button key={t.id} onClick={() => select(t.id)} className="block w-full truncate text-left text-fg-2 hover:text-fg">{t.qualified_name} <span className="text-muted">({t.confirmed ? "confirmed" : "possible"})</span></button>)}
            </section>
            <section className="rounded-lg border border-border bg-bg-2 p-2.5">
              <h3 className="mb-1 font-semibold text-fg">Potential impact of a change</h3>
              <p className="text-success-text">Confirmed ({d.impact.confirmed.length})</p>
              {d.impact.confirmed.map((i: any) => <button key={i.symbol.id} onClick={() => select(i.symbol.id)} className="block w-full truncate text-left text-fg-2 hover:text-fg">{i.symbol.qualified_name} <span className="text-muted">· distance {i.distance}</span></button>)}
              <p className="mt-1.5 text-warning-text">Possible / heuristic ({d.impact.potential.length})</p>
              {d.impact.potential.map((i: any) => <button key={i.symbol.id} onClick={() => select(i.symbol.id)} className="block w-full truncate text-left text-fg-2 hover:text-fg">{i.symbol.qualified_name} <span className="text-muted">· distance {i.distance}</span></button>)}
              {d.impact.exposed_routes.length > 0 && <p className="mt-1.5">Exposed routes: <span className="font-mono">{d.impact.exposed_routes.map((r: any) => r.qualified_name).join(", ")}</span></p>}
              <p className="mt-2 text-muted">{d.impact.note}</p>
            </section>
          </div>
        )}
      </aside>

      <section className="relative min-h-[60vh] flex-1" aria-label="Dependency graph">
        <div className="absolute inset-x-0 top-0 z-10 flex flex-wrap items-center gap-2 border-b border-border bg-bg/80 px-3 py-1.5 text-xs text-fg-2 backdrop-blur">
          <Network className="size-3.5 text-violet-text" />
          {d ? (d.mode === "modules" ? "Module import overview (bounded)" : `Neighbourhood of ${d.symbol.name} · depth ${depth}`) : "Loading…"}
          <span className="text-muted">· {nodes.length} nodes · {edges.length} edges</span>
          {(d?.truncated || capped) && <Badge tone="warning">truncated for performance</Badge>}
          <span className="ml-auto text-muted">Dynamic calls, reflection and DI are not fully resolved.</span>
        </div>
        <div className="absolute inset-0 top-9">
          {graph.isLoading && <Skeleton className="h-full rounded-none" />}
          {graph.error && <ErrorNote className="m-4">{(graph.error as Error).message}</ErrorNote>}
          {d && nodes.length === 0 && <Notice className="m-4">No dependency records match the current filters.</Notice>}
          {d && nodes.length > 0 && (view === "3d" && webgl && !lost ? (
            <Scene3D nodes={nodes} edges={edges} selected={symbol} onSelect={(id) => select(id)} reduced={reduced} onContextLost={() => setLost(true)} />
          ) : (
            <>
              {view === "3d" && <Notice tone="warning" className="absolute left-3 top-3 z-10"><Box className="mr-1 inline size-3" />3D view unavailable ({!webgl ? "no WebGL" : "context lost"}); showing 2D.</Notice>}
              <DependencyGraph nodes={nodes} edges={edges} center={symbol} onSelect={(id) => select(id)} />
            </>
          ))}
        </div>
      </section>
    </div>
  );
}

export default function DependenciesPage() {
  return <Suspense><div className="h-full"><RequireRepo>{(repo) => <Deps repo={repo} />}</RequireRepo></div></Suspense>;
}
