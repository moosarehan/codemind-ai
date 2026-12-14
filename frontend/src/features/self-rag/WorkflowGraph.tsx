"use client";
import { Background, BaseEdge, Controls, EdgeLabelRenderer, getBezierPath, Handle, MarkerType, MiniMap, Position, ReactFlow,
  type Edge, type EdgeProps, type Node, type NodeProps } from "@xyflow/react";
import { memo, useMemo } from "react";
import { cn } from "@/lib/utils";
import type { GraphStructure, ReflectionEvent } from "@/types/api";
import { NODE_META, nodeLabel } from "./nodes";

// Column/row layout of the real graph (backend/app/self_rag/graph.py).
const POS: Record<string, [number, number]> = {
  __start__: [0, 300], validate_input: [170, 300], contextualize_question: [380, 300], retrieval_decision: [600, 300],
  direct_generation: [840, 60], scope_and_usefulness_check: [1080, 60], direct_regeneration: [1080, -70], switch_to_retrieval: [1080, 190],
  retrieval_planner: [840, 340], retrieval_execution: [840, 450], evidence_merger: [840, 560], relevance_grader: [840, 670],
  evidence_sufficiency: [1080, 670], query_rewriter: [1080, 470], generation: [1320, 670], grounding_grader: [1560, 670],
  regenerate: [1560, 520], usefulness_grader: [1800, 670], insufficient_evidence: [1560, 840], finalize: [2040, 340], __end__: [2270, 340],
};

const GROUP_ACCENT: Record<string, string> = {
  input: "#94a3b8", decide: "#22d3ee", direct: "#6366f1", retrieve: "#8b5cf6", grade: "#c084fc", generate: "#a78bfa", verify: "#22c55e", end: "#f59e0b",
};

export type NodeState = "completed" | "failed" | "skipped" | "active" | "terminal";
interface WfData extends Record<string, unknown> { label: string; state: NodeState; visits: number; group: string; ms: number; selected: boolean }

const WorkflowNode = memo(function WorkflowNode({ data }: NodeProps<Node<WfData>>) {
  const accent = GROUP_ACCENT[data.group] ?? "#8b5cf6";
  const s = data.state;
  return (
    <div className={cn("relative w-[180px] rounded-xl border px-3 py-2 text-left shadow-sm transition-all",
      s === "completed" && "bg-surface", s === "failed" && "border-danger bg-danger/10", s === "skipped" && "border-dashed border-border bg-bg-2",
      s === "active" && "bg-surface", s === "terminal" && "w-[90px] rounded-full bg-bg-2 text-center",
      data.selected && "ring-2 ring-cyan")}
      style={s === "completed" || s === "active" ? { borderColor: accent, boxShadow: `0 0 0 1px ${accent}55, 0 8px 24px -12px ${accent}` } : undefined}>
      <Handle type="target" position={Position.Left} className="!size-1.5 !border-0 !bg-border-strong" />
      <div className="flex items-center gap-1.5">
        <span className="size-1.5 shrink-0 rounded-full" style={{ background: s === "skipped" ? "#475569" : s === "failed" ? "#f43f5e" : accent }} />
        <span className="truncate text-[11px] font-medium text-fg">{data.label}</span>
        {data.visits > 1 && <span className="ml-auto rounded bg-warning/20 px-1 text-[10px] font-semibold text-warning-text" title="Visited more than once (retry loop)">×{data.visits}</span>}
      </div>
      {s !== "terminal" && <div className="mt-0.5 text-[10px] text-muted">{s === "skipped" ? "not executed" : s === "failed" ? "error" : `${Math.round(data.ms)} ms`}</div>}
      <Handle type="source" position={Position.Right} className="!size-1.5 !border-0 !bg-border-strong" />
    </div>
  );
});

function FlowEdge({ id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data, markerEnd, style, label }: EdgeProps<Edge<{ taken: boolean; loop: boolean }>>) {
  const [path, lx, ly] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, curvature: data?.loop ? 0.6 : 0.25 });
  return (
    <>
      <BaseEdge id={id} path={path} markerEnd={markerEnd} style={style} />
      {data?.taken && <path d={path} fill="none" stroke="#22d3ee" strokeWidth={2} className="cm-dash-flow" opacity={0.9} />}
      {label && (
        <EdgeLabelRenderer>
          <div className={cn("pointer-events-none absolute rounded px-1 py-px font-mono text-[9px]", data?.taken ? "bg-bg text-cyan" : "bg-bg/80 text-muted")}
            style={{ transform: `translate(-50%,-50%) translate(${lx}px,${ly}px)` }}>{label}</div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

const nodeTypes = { wf: WorkflowNode };
const edgeTypes = { flow: FlowEdge };

/** The real LangGraph structure with the executed route highlighted (from the persisted reflection events). */
export function WorkflowGraph({ structure, route, events, selected, onSelect, height = 520 }:
  { structure: GraphStructure; route: string[]; events: ReflectionEvent[]; selected?: string | null; onSelect?: (n: string) => void; height?: number }) {
  const { nodes, edges } = useMemo(() => {
    const visits: Record<string, number> = {};
    route.forEach((n) => (visits[n] = (visits[n] ?? 0) + 1));
    const ms: Record<string, number> = {};
    const failed = new Set<string>();
    events.forEach((e) => { ms[e.node] = (ms[e.node] ?? 0) + (e.duration_ms ?? 0); if (e.status === "error") failed.add(e.node); });
    const full = ["__start__", ...route, "__end__"];
    const taken = new Set<string>();
    for (let i = 0; i + 1 < full.length; i++) taken.add(`${full[i]}>${full[i + 1]}`);
    const nodes: Node<WfData>[] = structure.nodes.map((n) => {
      const terminal = n === "__start__" || n === "__end__";
      const state: NodeState = terminal ? "terminal" : failed.has(n) ? "failed" : visits[n] ? "completed" : "skipped";
      return {
        id: n, type: "wf", position: { x: POS[n]?.[0] ?? 0, y: POS[n]?.[1] ?? 0 }, draggable: false,
        data: { label: terminal ? (n === "__start__" ? "START" : "END") : nodeLabel(n), state, visits: visits[n] ?? 0, group: NODE_META[n]?.group ?? "input", ms: ms[n] ?? 0, selected: selected === n },
      };
    });
    const edges: Edge<{ taken: boolean; loop: boolean }>[] = structure.edges.map((e, i) => {
      const isTaken = taken.has(`${e.source}>${e.target}`);
      const loop = (POS[e.target]?.[0] ?? 0) < (POS[e.source]?.[0] ?? 0);
      return {
        id: `e${i}`, source: e.source, target: e.target, type: "flow", label: e.label ?? undefined, data: { taken: isTaken, loop },
        style: { stroke: isTaken ? "#8b5cf6" : "var(--cm-border-strong)", strokeWidth: isTaken ? 2 : 1, opacity: isTaken ? 1 : 0.55 },
        markerEnd: { type: MarkerType.ArrowClosed, color: isTaken ? "#8b5cf6" : "#34405a", width: 16, height: 16 },
        zIndex: isTaken ? 1 : 0,
      };
    });
    return { nodes, edges };
  }, [structure, route, events, selected]);

  return (
    <div style={{ height }} className="overflow-hidden rounded-2xl border border-border bg-bg-2/60" role="img" aria-label={`Workflow graph. Executed route: ${route.map(nodeLabel).join(", ")}`}>
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} fitView fitViewOptions={{ padding: 0.12 }} minZoom={0.2}
        nodesConnectable={false} nodesDraggable={false} elementsSelectable proOptions={{ hideAttribution: true }}
        onNodeClick={(_, n) => onSelect?.(n.id)} colorMode="dark">
        <Background gap={22} size={1} color="var(--cm-border)" />
        <Controls showInteractive={false} position="bottom-left" />
        <MiniMap pannable zoomable nodeColor={(n) => ((n.data as WfData).state === "skipped" ? "#334155" : "#8b5cf6")} maskColor="rgba(8,11,18,0.7)" className="!hidden md:!block" />
      </ReactFlow>
    </div>
  );
}
