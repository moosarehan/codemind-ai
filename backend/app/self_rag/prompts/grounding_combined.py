"""ISSUP grounding in a single call: extract the material claims AND verify each against the evidence.

Equivalent to claims/1.0 + issup/1.1 run back to back, but one round trip (latency); kept switchable with
GROUNDING_SINGLE_CALL so the two-call variant remains available for comparison.
"""
from __future__ import annotations

from .common import UNTRUSTED_POLICY, evidence_blocks

VERSION = "issup-combined/1.1"


def build(question: str, answer: str, evidence: list[dict]) -> list[dict]:
    return [
        {"role": "system", "content": (
            "You are the ISSUP reflection step. First extract the material factual claims from the answer (one "
            "checkable statement each, about code behaviour, file locations, relationships, history, configuration). "
            "Record the evidence ids cited for each claim ([E#] markers near it) and whether it is repository-specific "
            "(false for general background knowledge). Skip opinions, headings, statements explicitly marked as "
            "inference or unknown, and statements about what the evidence does or does not show (limitations, "
            "'unresolved' notes): they are not claims about the repository. At most 15 claims, ids C1, C2, ...\n"
            "Then verify each claim against the evidence: SUPPORTED (the evidence states it), PARTIALLY_SUPPORTED "
            "(only part is shown), UNSUPPORTED (no evidence establishes it), CONTRADICTED (evidence says otherwise). "
            "General-knowledge claims may be SUPPORTED without evidence if standard and correct. "
            "overall: FULLY_SUPPORTED if every repository-specific claim is SUPPORTED; UNSUPPORTED if most material "
            "claims are unsupported/contradicted; otherwise PARTIALLY_SUPPORTED. needs_more_evidence=true when "
            "unsupported claims could probably be verified by retrieving more repository content. feedback: concrete "
            "fix instructions.\n" + UNTRUSTED_POLICY)},
        {"role": "user", "content": f"Question: {question}\n\nAnswer:\n{answer}\n\nEvidence:\n{evidence_blocks(evidence)}"},
    ]
