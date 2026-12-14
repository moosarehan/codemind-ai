"""Automated LLM-as-judge (NVIDIA model, temperature 0). These are automated judgements - not human
review and not independently measured accuracy. The rubric is used only here, never by the system
under test."""
from __future__ import annotations

from pydantic import BaseModel, Field

from app.integrations.model_provider import UsageTracker, get_provider
from app.self_rag.prompts import claim_extraction, grounding
from app.self_rag.schemas import ClaimList, GroundingEvaluation


class CorrectnessJudgement(BaseModel):
    correctness: float = Field(ge=0, le=1, description="Fraction of the rubric's key facts correctly stated")
    fabricates: bool = Field(description="Answer asserts repository facts contradicting the rubric or invents features")
    acknowledges_missing: bool = Field(description="Answer clearly says the information/feature is not present or cannot be established")
    rationale: str


JUDGE_SYSTEM = (
    "You are a strict grader for answers about a specific code repository. Compare the ANSWER with the REFERENCE "
    "RUBRIC written by the benchmark author. correctness = fraction of the rubric's key facts that the answer states "
    "correctly (0..1); for questions marked unanswerable, correctness = 1 only if the answer correctly says the "
    "feature/information does not exist or is not established. fabricates = true if the answer invents repository "
    "specifics that contradict the rubric. acknowledges_missing = true if the answer explicitly states the "
    "information is absent or could not be established. Keep the rationale to one sentence.")


async def judge_correctness(q: dict, answer: str, tracker: UsageTracker) -> dict:
    msg = [{"role": "system", "content": JUDGE_SYSTEM},
           {"role": "user", "content": f"QUESTION: {q['question']}\nANSWERABLE: {q['answerable']}\n"
                                       f"REFERENCE RUBRIC: {q['reference_rubric']}\n\nANSWER:\n{answer[:6000]}"}]
    j = await get_provider().structured(msg, CorrectnessJudgement, node="judge_correctness", tracker=tracker, max_tokens=400)
    return j.model_dump()


async def judge_grounding(q: dict, answer: str, evidence: list[dict], tracker: UsageTracker) -> dict:
    """Same ISSUP-style claim check applied uniformly to every mode's answer against *its own* evidence."""
    p = get_provider()
    claims = (await p.structured(claim_extraction.build(q["question"], answer), ClaimList, node="judge_claims",
                                 tracker=tracker, max_tokens=1500)).claims
    repo_claims = [c.model_dump() for c in claims if c.repository_specific][:12]
    if not repo_claims:
        return {"claims": 0, "grounded_pct": None, "unsupported_rate": None}
    if not evidence:
        return {"claims": len(repo_claims), "grounded_pct": 0.0, "unsupported_rate": 1.0}
    g = await p.structured(grounding.build(repo_claims, evidence[:12]), GroundingEvaluation, node="judge_grounding",
                           tracker=tracker, max_tokens=2000)
    v = {x.claim_id: x.status for x in g.verdicts}
    sup = sum(1 for c in repo_claims if v.get(c["claim_id"]) == "SUPPORTED")
    bad = sum(1 for c in repo_claims if v.get(c["claim_id"]) in ("UNSUPPORTED", "CONTRADICTED"))
    return {"claims": len(repo_claims), "grounded_pct": sup / len(repo_claims), "unsupported_rate": bad / len(repo_claims)}
