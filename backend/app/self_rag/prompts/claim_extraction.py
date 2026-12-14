"""Claim extraction prompt (first half of ISSUP)."""
from __future__ import annotations

VERSION = "claims/1.1"


def build(question: str, answer: str) -> list[dict]:
    return [
        {"role": "system", "content": (
            "Extract the material factual claims from the answer below. A claim is one checkable statement (about "
            "code behaviour, file locations, relationships, history, configuration...). For each, record the evidence "
            "ids cited for it in the answer ([E#] markers near the statement) and whether it is specific to the "
            "repository (false for general background knowledge). Skip opinions, headings, statements explicitly "
            "marked as inference or as unknown, and statements about what the evidence does or does not show "
            "(limitations, 'unresolved' notes). At most 15 claims; claim_id C1, C2, ...")},
        {"role": "user", "content": f"Question: {question}\n\nAnswer:\n{answer}"},
    ]
