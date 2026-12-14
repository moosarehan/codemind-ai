"use client";
import { Background, Controls, Handle, MarkerType, MiniMap, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { memo, useMemo } from "react";
import { Box, Braces, Database, FlaskConical, FunctionSquare, Globe, Layers, Puzzle } from "lucide-react";
import { useTheme } from "next-themes";
import { cn } from "@/lib/utils";

export interface DepNode { id: string; name?: string; qualified_name: string; symbol_type: string; file_path?: string; is_test?: boolean; start_line?: number }
export interface DepEdge { source_symbol_id: string; target_symbol_id: string; relationship_type: string; resolution_status: string; confidence?: number }

export const TYPE_STYLE: Record<string, { color: string; icon: typeof Box; shape: string; label: string }> = {
  function: { color: "#22d3ee", icon: FunctionSquare, shape: "rounded-lg", label: "Function" },
  method: { color: "#67e8f9", icon: FunctionSquare, shape: "rounded-lg", label: "Method" },
  class: { color: "#8b5cf6", icon: Braces, shape: "rounded-sm", label: "Class" },
  module: { color: "#94a3b8", icon: Layers, shape: "rounded-2xl", label: "Module" },
  route: { color: "#22c55e", icon: Globe, shape: "rounded-full", label: "API route" },
  model: { color: "#f59e0b", icon: Database, shape: "rounded-sm", label: "DB model" },
  component: { color: "#f0abfc", icon: Puzzle, shape: "rounded-xl", label: "Component" },
  test: { color: "#4ade80", icon: FlaskConical, shape: "rounded-lg", label: "Test" },
  type: { color: "#a5b4fc", icon: Box, shape: "rounded-md", label: "Type" },
};
export const RESOLUTION: Record<string, { dash?: string; color: string; label: string }> = {
  RESOLVED: { color: "#8b5cf6", label: "Confirmed (resolved)" },
  POSSIBLE: { color: "#f59e0b", dash: "6 4", label: "Possible (heuristic)" },
  UNRESOLVED: { color: "#f43f5e", dash: "2 4", label: "Unresolved reference" },
};

const typeOf = (n: DepNode) => (n.is_test ? "test" : TYPE_STYLE[n.symbol_type] ? n.symbol_type : n.symbol_type?.includes("model") ? "model" : "type");

interface D extends Record<string, unknown> { n: DepNode; center: boolean; dim: boolean }
const DepNodeView = memo(function DepNodeView({ data }: NodeProps<Node<D>>) {
  const t = TYPE_STYLE[typeOf(data.n)];
  const Icon = t.icon;
  return (
    <div className={cn("w-[220px] border bg-surface px-2.5 py-1.5 shadow-sm transition-opacity", t.shape, data.dim && "opacity-35", data.center && "ring-2 ring-cyan")}
      style={{ borderColor: `${t.color}aa`, boxShadow: data.center ? `0 0 24px -6px ${t.color}` : undefined }}>
      <Handle type="target" position={Position.Left} className="!size-1.5 !border-0" style={{ background: t.color }} />
      <div className="flex items-center gap-1.5">
        <Icon className="size-3.5 shrink-0" style={{ color: t.color }} aria-hidden />
        <span className="truncate text-[11px] font-medium text-fg">{data.n.name ?? data.n.qualified_name.split(".").pop()}</span>
      </div>
      <div className="truncate font-mono text-[9px] text-muted">{t.label} · {data.n.qualified_name}</div>
      <Handle type="source" position={Position.Right} className="!size-1.5 !border-0" style={{ background: t.color }} />
    </div>
  );
});
const nodeTypes = { dep: DepNodeView };

/** Column layout: callers | selected | callees | other (symbol mode), or a grid of modules (overview mode). */
export function DependencyGraph({ nodes, edges, center, onSelect, height }: { nodes: DepNode[]; edges: DepEdge[]; center: string | null; onSelect: (id: string) => void; height?: number | string }) {
  const { resolvedTheme } = useTheme();
  const flow = useMemo(() => {
    const incoming = new Set(edges.filter((e) => e.target_symbol_id === center).map((e) => e.source_symbol_id));
    const outgoing = new Set(edges.filter((e) => e.source_symbol_id === center).map((e) => e.target_symbol_id));
    const rows: Record<number, number> = {};
    const cols = Math.max(3, Math.ceil(Math.sqrt(Math.max(1, nodes.length))));
    const fn: Node<D>[] = nodes.map((n, i) => {
      const col = center ? (n.id === center ? 1 : incoming.has(n.id) ? 0 : outgoing.has(n.id) ? 2 : 3) : i % cols;
      rows[col] = (rows[col] ?? 0) + 1;
      const y = center ? (n.id === center ? 0 : rows[col] * 72 - 36) : Math.floor(i / cols) * 86;
      return { id: n.id, type: "dep", position: { x: col * 290, y }, data: { n, center: n.id === center, dim: !!center && n.id !== center && !incoming.has(n.id) && !outgoing.has(n.id) } };
    });
    const ids = new Set(nodes.map((n) => n.id));
    const fe: Edge[] = edges.filter((e) => ids.has(e.source_symbol_id) && ids.has(e.target_symbol_id)).map((e, i) => {
      const r = RESOLUTION[e.resolution_status] ?? RESOLUTION.POSSIBLE;
      const hot = !!center && (e.source_symbol_id === center || e.target_symbol_id === center);
      return {
        id: `d${i}`, source: e.source_symbol_id, target: e.target_symbol_id, label: e.relationship_type, animated: hot,
        style: { stroke: r.color, strokeDasharray: r.dash, strokeWidth: hot ? 2 : 1, opacity: center && !hot ? 0.35 : 0.9 },
        labelStyle: { fontSize: 9, fill: "var(--cm-muted)" }, labelBgStyle: { fill: "var(--cm-bg)" }, markerEnd: { type: MarkerType.ArrowClosed, color: r.color },
      };
    });
    return { fn, fe };
  }, [nodes, edges, center]);

  return (
    <div style={{ height: height ?? "100%" }} className="h-full">
      <ReactFlow nodes={flow.fn} edges={flow.fe} nodeTypes={nodeTypes} fitView minZoom={0.15} proOptions={{ hideAttribution: true }}
        nodesConnectable={false} onNodeClick={(_, n) => onSelect(n.id)} colorMode={resolvedTheme === "light" ? "light" : "dark"}>
        <Background gap={24} size={1} color="var(--cm-border)" />
        <Controls position="bottom-left" />
        <MiniMap pannable zoomable className="!hidden md:!block" nodeColor={(n) => TYPE_STYLE[typeOf((n.data as D).n)].color} maskColor="rgba(8,11,18,0.65)" />
      </ReactFlow>
    </div>
  );
}
