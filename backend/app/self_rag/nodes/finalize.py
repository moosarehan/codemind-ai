"""Node 16 (finalize) and Node 17 (insufficient evidence response)."""
from __future__ import annotations

import re
import time

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from app.database.models import Repository
from app.database.session import session_scope
from app.retrieval.evidence import Evidence
from app.self_rag.prompts import grounded_answer as PGA
from app.self_rag.prompts import regeneration as PR

from .base import answer_text, evidence_token_budget, event, services, traced
from .grounding_grader import validate_citations

CITE = re.compile(r"\[(E\d+)\]")


def render_citations(answer: str, relevant: list[dict]) -> tuple[str, list[dict]]:
    """Replace [E#] with sequential [n] for accepted evidence; drop markers that reference nothing."""
    accepted = {e["evidence_id"]: e for e in relevant}
    order: dict[str, int] = {}

    def sub(m: re.Match) -> str:
        eid = m.group(1)
        if eid not in accepted:
            return ""
        if eid not in order:
            order[eid] = len(order) + 1
        return f"[{order[eid]}]"

    text = CITE.sub(sub, answer)
    text = re.sub(r"(\[\d+\])(?:\1)+", r"\1", text)
    citations = []
    for eid, n in sorted(order.items(), key=lambda x: x[1]):
        e = Evidence(**accepted[eid])
        citations.append({
            "number": n, "evidence_id": eid, "source_type": e.source_type, "citation_type": e.citation_type(),
            "label": e.label(), "file_path": e.file_path, "start_line": e.start_line, "end_line": e.end_line,
            "page_number": e.page_number, "commit_sha": e.commit_sha, "url": e.source_url, "chunk_id": e.chunk_id,
            "snapshot_id": e.snapshot_id, "symbol": e.qualified_symbol or e.symbol, "snippet": e.content[:600],
            "relevance": e.metadata.get("relevance"),
        })
    return text.strip(), citations


def _git_note(state: dict) -> str | None:
    if not (state.get("retrieval_plan") or {}).get("git_history"):
        return None
    with session_scope() as db:
        repo = db.get(Repository, state["repository_id"])
        return repo.git_history_note if repo else None


def _usage(config) -> dict:
    return services(config).tracker.summary()


@traced("finalize")
async def finalize(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    if state.get("final_status") == "rejected":
        msg = state.get("final_answer") or "Request rejected."
        return {"messages": [AIMessage(content=msg)], "token_usage": _usage(config),
                **event(state, "finalize", "Returned validation error.", status="error", started=t0)}
    limitations = list(state.get("limitations") or [])
    answer = state.get("candidate_answer") or ""
    citations: list[dict] = []
    status = "answered"
    if state.get("retrieval_required"):
        answer, citations = render_citations(answer, state.get("relevant_documents") or [])
        g = state.get("grounding_result") or {}
        if g.get("overall") and g.get("overall") != "FULLY_SUPPORTED":
            unsupported = [c["text"] for c in state.get("answer_claims") or [] if c.get("status") in ("UNSUPPORTED", "CONTRADICTED")]
            limitations.append("Automated grounding check rated this answer " + g["overall"].replace("_", " ").lower()
                               + (f"; unverified statements: {'; '.join(unsupported[:3])}" if unsupported else "."))
            status = "partial"
        if (state.get("sufficiency") or {}).get("status") not in (None, "SUFFICIENT"):
            missing = (state.get("sufficiency") or {}).get("missing_information") or []
            if missing:
                limitations.append("Evidence did not establish: " + "; ".join(missing[:3]))
            status = "partial"
        note = _git_note(state)
        if note:
            limitations.append(note)
    score = state.get("usefulness_score")
    if score is not None and score < svc.settings.usefulness_threshold:
        limitations.append(f"Automated usefulness rating {score}/5 is below the {svc.settings.usefulness_threshold}/5 "
                           "threshold after the allowed revisions.")
    limitations = list(dict.fromkeys(limitations))
    final = answer
    if limitations:
        final += "\n\n**Limitations**\n" + "\n".join(f"- {x}" for x in limitations)
    return {"final_answer": final, "citations": citations, "limitations": limitations, "final_status": status,
            "messages": [AIMessage(content=final)], "token_usage": _usage(config),
            **event(state, "finalize", f"Final answer ({status}) with {len(citations)} verified citation(s).",
                    {"citations": len(citations), "status": status, "limitations": limitations}, started=t0)}


@traced("insufficient_evidence")
async def insufficient_evidence(state: dict, config: RunnableConfig) -> dict:
    """Terminal route when retries are exhausted: partial grounded answer or explicit absence of evidence."""
    t0 = time.perf_counter()
    svc = services(config)
    repo = state.get("repository_name") or "the repository"
    relevant = list(state.get("relevant_documents") or [])
    suff = state.get("sufficiency") or {}
    limitations = list(state.get("limitations") or [])
    timed_out = time.time() > (state.get("deadline") or 1e18)
    if timed_out:
        limitations.append("The maximum execution time was reached before all checks completed.")
    citations: list[dict] = []
    reason: str
    if not state.get("retrieval_required"):
        # Direct route exhausted its revisions: return the best direct answer with a note.
        text = state.get("candidate_answer") or "I could not produce a sufficiently useful answer."
        limitations.append("The answer did not reach the usefulness threshold within the allowed revisions.")
        reason = "direct route retry limit"
    elif not relevant:
        searched = list(dict.fromkeys((state.get("query_history") or []) + (state.get("search_queries") or [])))[:6]
        missing = suff.get("missing_information") or []
        text = (f"I could not find evidence in **{repo}** (indexed snapshot) that answers this question. "
                f"I searched the repository index for: {', '.join(repr(s) for s in searched) or 'the question'}"
                + (f", but nothing established: {'; '.join(missing[:3])}." if missing else ", without relevant results.")
                + " This may mean the feature or information does not exist in this snapshot. I have not guessed an answer.")
        reason = "no relevant evidence"
    else:
        ev = evidence_token_budget(relevant, svc.settings.max_evidence_context_tokens)
        grounding = state.get("grounding_result") or {}
        supported = [c for c in state.get("answer_claims") or [] if c.get("status") == "SUPPORTED"]
        if grounding and state.get("candidate_answer"):
            # Grounding retries exhausted: keep only verified claims.
            unsupported = [c for c in state.get("answer_claims") or [] if c.get("status") != "SUPPORTED"]
            msgs = PR.build(state["standalone_question"], state["candidate_answer"], ev, unsupported,
                            "Remove every statement that is not listed as supported; keep only verified claims: "
                            + "; ".join(c["text"] for c in supported[:12]), repo)
            reason = "grounding retry limit: unsupported claims removed"
        else:
            msgs = PGA.build(state["standalone_question"], ev, [], repo, partial=True, missing=suff.get("missing_information"))
            reason = "retrieval retry limit: partial answer"
        text = await answer_text(svc, msgs, node="insufficient_evidence", attempt=state.get("generation_attempts", 0) + 1)
        det = validate_citations(text, relevant, state["snapshot_id"])
        text, citations = render_citations(text, relevant)
        if det["unknown_paths"]:
            limitations.append(f"Mentions of unverified paths were detected: {det['unknown_paths']}")
        missing = suff.get("missing_information") or []
        limitations.append("Retrieval/generation retry limits were reached; this answer is partial"
                           + (f" and does not establish: {'; '.join(missing[:3])}" if missing else "") + ".")
    limitations = list(dict.fromkeys(limitations))
    final = text.strip() + ("\n\n**Limitations**\n" + "\n".join(f"- {x}" for x in limitations) if limitations else "")
    return {"final_answer": final, "citations": citations, "limitations": limitations, "final_status": "insufficient_evidence",
            "messages": [AIMessage(content=final)], "token_usage": _usage(config),
            **event(state, "insufficient_evidence", f"Returned a conservative response ({reason}).",
                    {"reason": reason, "citations": len(citations)}, started=t0)}
