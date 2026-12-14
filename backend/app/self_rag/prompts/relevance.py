"""ISREL relevance grading prompt (batched)."""
from __future__ import annotations

from .common import UNTRUSTED_POLICY, evidence_blocks

VERSION = "isrel/1.1"


def build(question: str, evidence: list[dict]) -> list[dict]:
    return [
        {"role": "system", "content": (
            "You are the ISREL reflection step. For EACH evidence block, judge whether it helps answer the question "
            "about this repository.\n"
            "- RELEVANT: directly contains information needed for the answer.\n"
            "- PARTIALLY_RELEVANT: useful context or one part of a multi-part answer (e.g. a caller, a related test, "
            "a commit touching the code).\n"
            "- IRRELEVANT: does not help (similar words only, unrelated code).\n"
            "Do not rely on keyword overlap alone. score is your estimate in [0,1]. explanation is one short sentence; "
            "relevant_sections lists line ranges or very short quotes. Grade every evidence_id exactly once.\n"
            + UNTRUSTED_POLICY)},
        {"role": "user", "content": f"Question: {question}\n\nEvidence:\n{evidence_blocks(evidence, 3500)}"},
    ]
