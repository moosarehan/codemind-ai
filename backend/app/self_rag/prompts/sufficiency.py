"""Evidence sufficiency evaluation prompt."""
from __future__ import annotations

from .common import UNTRUSTED_POLICY, evidence_blocks

VERSION = "sufficiency/1.0"


def build(question: str, decision: dict, evidence: list[dict], notes: str) -> list[dict]:
    return [
        {"role": "system", "content": (
            "Decide whether the relevant evidence below is sufficient to answer the question accurately with "
            "citations. Check: required source coverage (code, docs, tests, history, issues as the question needs), "
            "required symbols, missing dependencies, missing Git history or tests, and contradictions between sources "
            "(e.g. documentation vs implementation). SUFFICIENT = a complete, grounded answer is possible; PARTIAL = "
            "a useful but incomplete answer is possible; INSUFFICIENT = key evidence is missing. List concrete "
            "missing_information items that further retrieval could find. Contradictions are not missing information: "
            "if both sides of a discrepancy are present, report them under contradictions and treat that aspect as covered.\n"
            + UNTRUSTED_POLICY)},
        {"role": "user", "content": (
            f"Question: {question}\nExpected sources: {decision.get('required_sources')}\n{notes}\n\n"
            f"Relevant evidence:\n{evidence_blocks(evidence, 2500) or '(none)'}")},
    ]
