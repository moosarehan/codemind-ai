"""Node 13 - ISSUP grounding: deterministic citation validation + claim extraction + claim verification."""
from __future__ import annotations

import re
import time

from langchain_core.runnables import RunnableConfig
from sqlalchemy import select

from app.database.models import RepositoryFile
from app.database.session import session_scope
from app.self_rag.prompts import claim_extraction as PC
from app.self_rag.prompts import grounding as PG
from app.self_rag.prompts import grounding_combined as PGC
from app.self_rag.schemas import ClaimList, CombinedGrounding, GroundingEvaluation

from .base import evidence_token_budget, event, services, traced

CITE = re.compile(r"\[(E\d+)\]")
PATH_MENTION = re.compile(r"`([\w.\-]+(?:/[\w.\-]+)+\.\w{1,6})`|(?<![\w/])((?:[\w\-]+/)+[\w\-]+\.(?:py|tsx?|jsx?|md|json|ya?ml|toml|sql|java|go|rs|cs|kt|c|cpp|h))\b")


def validate_citations(answer: str, relevant: list[dict], snapshot_id: str) -> dict:
    """Deterministic checks: cited ids exist among accepted evidence with valid boundaries; mentioned paths exist."""
    accepted = {e["evidence_id"]: e for e in relevant}
    cited = CITE.findall(answer)
    invalid = sorted({c for c in cited if c not in accepted})
    bad_bounds = []
    for c in set(cited) - set(invalid):
        e = accepted[c]
        if e.get("start_line") is not None and (e.get("end_line") is None or e["end_line"] < e["start_line"] or e["start_line"] < 1):
            bad_bounds.append(c)
    mentioned = {m.group(1) or m.group(2) for m in PATH_MENTION.finditer(answer)}
    unknown_paths: list[str] = []
    if mentioned:
        with session_scope() as db:
            known = set(db.scalars(select(RepositoryFile.path).where(RepositoryFile.snapshot_id == snapshot_id)))
        evidence_paths = {e.get("file_path") for e in relevant}
        for p in mentioned:
            if p not in known and p not in evidence_paths and not any(k.endswith("/" + p) or k == p for k in known):
                unknown_paths.append(p)
    return {"cited_ids": sorted(set(cited)), "invalid_citations": invalid, "invalid_boundaries": bad_bounds,
            "unknown_paths": sorted(unknown_paths), "citation_count": len(cited),
            "valid": not invalid and not bad_bounds and not unknown_paths}


@traced("grounding_grader")
async def grounding_grader(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    answer = state.get("candidate_answer") or ""
    relevant = list(state.get("relevant_documents") or [])
    det = validate_citations(answer, relevant, state["snapshot_id"])
    if svc.settings.grounding_single_call:
        claim_dicts, result = await _single_call(svc, state, answer, relevant, det)
        prompts = [PGC.VERSION]
    else:
        claim_dicts, result = await _two_calls(svc, state, answer, relevant, det)
        prompts = [PC.VERSION, PG.VERSION]
    return _finish(state, t0, det, claim_dicts, result, prompts)


def _grading_evidence(relevant: list[dict], cited: set[str], budget: int) -> list[dict]:
    """Cited evidence first, then the rest of the accepted evidence the answer writer also saw, within the same token
    budget. A claim cited to the wrong item can still be verified against the item that actually states it."""
    ordered = [e for e in relevant if e["evidence_id"] in cited] + [e for e in relevant if e["evidence_id"] not in cited]
    return evidence_token_budget(ordered, budget)


async def _single_call(svc, state: dict, answer: str, relevant: list[dict], det: dict) -> tuple[list[dict], dict]:
    ev = _grading_evidence(relevant, set(det["cited_ids"]), svc.settings.max_evidence_context_tokens)
    try:
        # Long answers (overviews) produce many claims; leave enough room so the JSON is never cut off.
        g = await svc.llm.structured(PGC.build(state["standalone_question"], answer, ev), CombinedGrounding,
                                     node="grounding_grader", tracker=svc.tracker, max_tokens=4096)
    except Exception:
        # Unparseable single-call output: fall back to the two-call ISSUP check rather than a blanket verdict.
        return await _two_calls(svc, state, answer, relevant, det)
    claim_dicts = [{"claim_id": c.claim_id, "text": c.text, "cited_evidence": c.cited_evidence,
                    "repository_specific": c.repository_specific} for c in g.claims]
    verdicts = [{"claim_id": c.claim_id, "status": c.status, "supporting_evidence": c.supporting_evidence,
                 "contradicting_evidence": c.contradicting_evidence, "explanation": c.explanation,
                 "missing_evidence": c.missing_evidence} for c in g.claims]
    if not claim_dicts:
        return [], {"verdicts": [], "overall": "FULLY_SUPPORTED" if det["valid"] else "PARTIALLY_SUPPORTED",
                    "needs_more_evidence": False, "feedback": "No material factual claims were extracted."}
    return claim_dicts, {"verdicts": verdicts, "overall": g.overall, "needs_more_evidence": g.needs_more_evidence,
                         "feedback": g.feedback}


async def _two_calls(svc, state: dict, answer: str, relevant: list[dict], det: dict) -> tuple[list[dict], dict]:
    try:
        claims = (await svc.llm.structured(PC.build(state["standalone_question"], answer), ClaimList,
                                           node="claim_extraction", tracker=svc.tracker, max_tokens=1500)).claims
    except Exception:
        claims = []
    claim_dicts = [c.model_dump() for c in claims][:15]
    if claim_dicts:
        cited_ids = {i for c in claim_dicts for i in c["cited_evidence"]} | set(det["cited_ids"])
        ev = _grading_evidence(relevant, cited_ids, svc.settings.max_evidence_context_tokens)
        try:
            g = await svc.llm.structured(PG.build(claim_dicts, ev), GroundingEvaluation, node="grounding_grader",
                                         tracker=svc.tracker, max_tokens=2000)
            result = g.model_dump()
        except Exception:
            result = {"verdicts": [], "overall": "PARTIALLY_SUPPORTED", "needs_more_evidence": False,
                      "feedback": "Grounding grader output invalid; answer treated as partially supported."}
    else:
        # No extractable claims: a deterministic-only judgement.
        result = {"verdicts": [], "overall": "FULLY_SUPPORTED" if det["valid"] else "PARTIALLY_SUPPORTED",
                  "needs_more_evidence": False, "feedback": "No material factual claims were extracted."}
    return claim_dicts, result


def _finish(state: dict, t0: float, det: dict, claim_dicts: list[dict], result: dict, prompts: list[str]) -> dict:
    # Repository-specific claims with no citation at all are unsupported by construction.
    by_id = {v["claim_id"]: v for v in result["verdicts"]}
    for c in claim_dicts:
        v = by_id.get(c["claim_id"])
        if c["repository_specific"] and not c["cited_evidence"] and v and v["status"] == "SUPPORTED":
            v["status"] = "PARTIALLY_SUPPORTED"
            v["explanation"] = (v.get("explanation") or "") + " (no citation in the answer)"
    verdicts = result["verdicts"]
    if verdicts:
        bad = [v for v in verdicts if v["status"] in ("UNSUPPORTED", "CONTRADICTED")]
        partial = [v for v in verdicts if v["status"] == "PARTIALLY_SUPPORTED"]
        if not bad and not partial:
            result["overall"] = "FULLY_SUPPORTED"
        elif len(bad) > len(verdicts) / 2:
            result["overall"] = "UNSUPPORTED"
        else:
            result["overall"] = "PARTIALLY_SUPPORTED"
    if not det["valid"] and result["overall"] == "FULLY_SUPPORTED":
        result["overall"] = "PARTIALLY_SUPPORTED"
        result["feedback"] = (result.get("feedback") or "") + " Fix citations: " + "; ".join(
            filter(None, [f"invalid ids {det['invalid_citations']}" if det["invalid_citations"] else "",
                          f"unknown paths {det['unknown_paths']}" if det["unknown_paths"] else ""]))
    result["deterministic"] = det
    claims_view = []
    for c in claim_dicts:
        v = by_id.get(c["claim_id"], {})
        claims_view.append({**c, "status": v.get("status", "UNVERIFIED"), "explanation": v.get("explanation", ""),
                            "missing_evidence": v.get("missing_evidence"),
                            "contradicting_evidence": v.get("contradicting_evidence", [])})
    n_sup = sum(1 for c in claims_view if c["status"] == "SUPPORTED")
    summary = (f"ISSUP: {result['overall']} - {n_sup}/{len(claims_view)} claims supported; citations "
               f"{'valid' if det['valid'] else 'INVALID'} ({det['citation_count']} markers)")
    return {"grounding_result": result, "answer_claims": claims_view,
            "reflection_feedback": result.get("feedback", ""),
            **event(state, "grounding_grader", summary,
                    {"overall": result["overall"], "claims": claims_view, "deterministic": det,
                     "needs_more_evidence": result.get("needs_more_evidence"),
                     "prompts": prompts}, started=t0)}
