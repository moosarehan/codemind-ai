"use client";
import { ChevronDown, ChevronRight, File, FileCode2, FileJson, FileText, FlaskConical, Folder, FolderOpen } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { cn } from "@/lib/utils";
import type { TreeFile } from "@/types/api";

interface Node { name: string; path: string; children: Map<string, Node>; file?: TreeFile }
interface Row { node: Node; depth: number }
const ROW = 26;

function build(files: TreeFile[]): Node {
  const root: Node = { name: "", path: "", children: new Map() };
  for (const f of files) {
    let cur = root;
    const parts = f.path.split("/");
    parts.forEach((p, i) => {
      if (!cur.children.has(p)) cur.children.set(p, { name: p, path: parts.slice(0, i + 1).join("/"), children: new Map() });
      cur = cur.children.get(p)!;
      if (i === parts.length - 1) cur.file = f;
    });
  }
  return root;
}

function flatten(node: Node, open: Set<string>, depth = 0, out: Row[] = []): Row[] {
  const kids = [...node.children.values()].sort((a, b) => Number(!!a.file) - Number(!!b.file) || a.name.localeCompare(b.name));
  for (const k of kids) {
    out.push({ node: k, depth });
    if (!k.file && open.has(k.path)) flatten(k, open, depth + 1, out);
  }
  return out;
}

function FileIcon({ f }: { f: TreeFile }) {
  if (f.category === "TEST") return <FlaskConical className="size-3.5 text-success-text" aria-hidden />;
  if (f.category === "DOCUMENTATION") return <FileText className="size-3.5 text-cyan" aria-hidden />;
  if (f.category === "CONFIGURATION") return <FileJson className="size-3.5 text-warning-text" aria-hidden />;
  if (f.category === "SOURCE_CODE") return <FileCode2 className="size-3.5 text-violet-text" aria-hidden />;
  return <File className="size-3.5 text-muted" aria-hidden />;
}

/** Virtualized, keyboard-navigable tree (role="tree"; arrows, Home/End, Enter). */
export function FileTree({ files, selected, onSelect, filter }: { files: TreeFile[]; selected: string | null; onSelect: (p: string) => void; filter: string }) {
  const [open, setOpen] = useState<Set<string>>(() => new Set());
  const [focus, setFocus] = useState(0);
  const [scrollTop, setScrollTop] = useState(0);
  const [height, setHeight] = useState(600);
  const box = useRef<HTMLDivElement>(null);

  const visible = useMemo(() => (filter ? files.filter((f) => f.path.toLowerCase().includes(filter.toLowerCase())) : files), [files, filter]);
  const root = useMemo(() => build(visible), [visible]);
  const effectiveOpen = useMemo(() => {
    if (!filter && !selected) return open;
    const s = new Set(open);
    const paths = filter ? visible.map((f) => f.path) : selected ? [selected] : [];
    for (const p of paths) p.split("/").slice(0, -1).forEach((_, i, a) => s.add(a.slice(0, i + 1).join("/")));
    return s;
  }, [open, filter, visible, selected]);
  const rows = useMemo(() => flatten(root, effectiveOpen), [root, effectiveOpen]);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setHeight(el.clientHeight));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const toggle = (p: string) => setOpen(() => {
    const n = new Set(effectiveOpen);
    if (n.has(p)) n.delete(p);
    else n.add(p);
    return n;
  });
  const start = Math.max(0, Math.floor(scrollTop / ROW) - 8);
  const end = Math.min(rows.length, Math.ceil((scrollTop + height) / ROW) + 8);

  function onKey(e: KeyboardEvent) {
    const r = rows[focus];
    const move = (i: number) => {
      const n = Math.max(0, Math.min(rows.length - 1, i));
      setFocus(n);
      const el = box.current;
      if (el && (n * ROW < el.scrollTop || (n + 1) * ROW > el.scrollTop + el.clientHeight)) el.scrollTop = n * ROW - el.clientHeight / 2;
    };
    if (e.key === "ArrowDown") { e.preventDefault(); move(focus + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); move(focus - 1); }
    else if (e.key === "Home") { e.preventDefault(); move(0); }
    else if (e.key === "End") { e.preventDefault(); move(rows.length - 1); }
    else if (e.key === "ArrowRight" && r && !r.node.file && !effectiveOpen.has(r.node.path)) { e.preventDefault(); toggle(r.node.path); }
    else if (e.key === "ArrowLeft" && r && !r.node.file && effectiveOpen.has(r.node.path)) { e.preventDefault(); toggle(r.node.path); }
    else if ((e.key === "Enter" || e.key === " ") && r) { e.preventDefault(); r.node.file ? onSelect(r.node.path) : toggle(r.node.path); }
  }

  return (
    <div ref={box} role="tree" aria-label="Repository files" tabIndex={0} onKeyDown={onKey} onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)}
      aria-activedescendant={rows[focus] ? `tree-${focus}` : undefined}
      className="relative h-full overflow-auto outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-focus">
      <div style={{ height: rows.length * ROW }} className="relative">
        {rows.slice(start, end).map((r, k) => {
          const i = start + k;
          const isDir = !r.node.file;
          const isOpen = effectiveOpen.has(r.node.path);
          return (
            <div key={r.node.path} id={`tree-${i}`} role="treeitem" aria-level={r.depth + 1} aria-expanded={isDir ? isOpen : undefined}
              aria-selected={selected === r.node.path} onClick={() => { setFocus(i); isDir ? toggle(r.node.path) : onSelect(r.node.path); }}
              style={{ top: i * ROW, height: ROW, paddingLeft: 8 + r.depth * 14 }}
              className={cn("absolute inset-x-0 flex cursor-pointer items-center gap-1.5 truncate pr-2 text-xs",
                selected === r.node.path ? "bg-violet/15 text-fg" : "text-fg-2 hover:bg-surface-2 hover:text-fg", focus === i && "ring-1 ring-inset ring-violet/50")}>
              {isDir ? <>{isOpen ? <ChevronDown className="size-3 shrink-0" /> : <ChevronRight className="size-3 shrink-0" />}{isOpen ? <FolderOpen className="size-3.5 shrink-0 text-indigo" /> : <Folder className="size-3.5 shrink-0 text-indigo" />}</>
                : <><span className="w-3 shrink-0" /><FileIcon f={r.node.file!} /></>}
              <span className="truncate">{r.node.name}</span>
              {r.node.file?.language && <span className="ml-auto shrink-0 font-mono text-[10px] text-muted">{r.node.file.language}</span>}
            </div>
          );
        })}
      </div>
      {!rows.length && <p className="p-3 text-xs text-muted">No matching files.</p>}
    </div>
  );
}
