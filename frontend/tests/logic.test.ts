import { describe, expect, it } from "vitest";
import { diffToSides } from "@/features/explorer/monaco";
import { answerKind } from "@/features/self-rag/nodes";
import { citationTarget } from "@/features/citations/citations";
import { parseSseBuffer } from "@/lib/streaming/sse";
import type { CitationT } from "@/types/api";

const cite = (p: Partial<CitationT>): CitationT => ({
  number: 1, evidence_id: "E1", source_type: "SOURCE_CODE", label: "x", file_path: null, start_line: null, end_line: null,
  page_number: null, commit_sha: null, url: null, chunk_id: null, snapshot_id: null, ...p,
});

describe("SSE parser", () => {
  it("parses named events, JSON data, comments and CRLF", () => {
    const { events, rest } = parseSseBuffer(': keep-alive\r\n\r\nevent: node_start\r\ndata: {"node":"generation"}\r\n\r\nevent: final\ndata: {"answer":"a"}\n\nevent: par');
    expect(events).toEqual([{ event: "node_start", data: { node: "generation" }, id: undefined }, { event: "final", data: { answer: "a" }, id: undefined }]);
    expect(rest).toBe("event: par");
  });
  it("joins multi-line data and keeps ids for de-duplication", () => {
    const { events } = parseSseBuffer("id: 7\ndata: line1\ndata: line2\n\n");
    expect(events[0]).toEqual({ event: "message", data: "line1\nline2", id: "7" });
  });
});

describe("citation targets", () => {
  it("opens code citations pinned to the cited snapshot and range", () => {
    const t = citationTarget("R1", cite({ file_path: "app/auth.py", start_line: 10, end_line: 20, snapshot_id: "S-old" }));
    expect(t.href).toBe("/explorer?repo=R1&path=app%2Fauth.py&start=10&end=20&snapshot=S-old");
  });
  it("opens commits in the history explorer", () => {
    expect(citationTarget("R1", cite({ source_type: "GIT_HISTORY", commit_sha: "abc" })).href).toBe("/git-history?repo=R1&sha=abc");
  });
  it("only links issues out to github.com", () => {
    expect(citationTarget("R1", cite({ source_type: "ISSUE", url: "https://github.com/o/r/issues/1" })).external).toBe("https://github.com/o/r/issues/1");
    expect(citationTarget("R1", cite({ source_type: "ISSUE", url: "https://evil.example/1" })).external).toBeUndefined();
  });
});

describe("answer classification uses recorded labels only", () => {
  it("maps backend statuses", () => {
    expect(answerKind({ retrieval_required: false, grounding_label: null, final_status: "answered" })).toBe("general");
    expect(answerKind({ retrieval_required: true, grounding_label: "FULLY_SUPPORTED", final_status: "answered" })).toBe("grounded");
    expect(answerKind({ retrieval_required: true, grounding_label: "PARTIALLY_SUPPORTED", final_status: "partial" })).toBe("partial");
    expect(answerKind({ retrieval_required: true, grounding_label: null, final_status: "insufficient_evidence" })).toBe("insufficient");
    expect(answerKind({ retrieval_required: true, grounding_label: null, final_status: "error" })).toBe("failed");
    expect(answerKind(null)).toBe("unverified");
    expect(answerKind(null, "ERROR")).toBe("failed");
  });
});

describe("unified diff to Monaco sides", () => {
  it("separates removed and added lines and keeps context", () => {
    const d = diffToSides("--- a/f.py\n+++ b/f.py\n@@ -1,3 +1,3 @@\n def f():\n-    return 1\n+    return 2\n x = 1");
    expect(d.original).toContain("return 1");
    expect(d.original).not.toContain("return 2");
    expect(d.modified).toContain("return 2");
    expect(d.modified).toContain(" x = 1".slice(1));
  });
});
