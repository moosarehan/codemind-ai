import type { NextRequest } from "next/server";
import { forward, jsonError } from "@/lib/api/bff";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

type Ctx = { params: Promise<{ path: string[] }> };

// Only FastAPI's documented /api/* surface (plus health probes) is reachable through the proxy.
const ALLOWED_ROOTS = new Set(["auth", "workspaces", "repositories", "jobs", "conversations", "chat", "reflection",
  "graph", "integrations", "system", "health", "ready"]);

async function handle(req: NextRequest, ctx: Ctx) {
  const { path } = await ctx.params;
  if (!path.length || !ALLOWED_ROOTS.has(path[0]) || path.some((p) => p === ".." || p === "." || p.includes("\\"))) {
    return jsonError(404, "not_found", "Not found");
  }
  const encoded = path.map(encodeURIComponent).join("/");
  // Health probes live at the backend root, not under /api.
  if (path[0] === "health" || path[0] === "ready") return forward(req, `/${path[0]}`);
  return forward(req, `/api/${encoded}`);
}

export { handle as GET, handle as POST, handle as PATCH, handle as PUT, handle as DELETE };
