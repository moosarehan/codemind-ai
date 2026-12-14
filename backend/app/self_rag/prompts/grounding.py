"""ISSUP grounding evaluation prompt (second half of ISSUP)."""
from __future__ import annotations

from .common import UNTRUSTED_POLICY, evidence_blocks

VERSION = "issup/1.2"


def build(claims: list[dict], evidence: list[dict]) -> list[dict]:
    claim_text = "\n".join(f"{c['claim_id']}: {c['text']} (cited: {c.get('cited_evidence') or 'none'}; "
                           f"repository_specific={c.get('repository_specific', True)})" for c in claims)
    return [
        {"role": "system", "content": (
            "You are the ISSUP reflection step. For each claim decide whether the evidence actually establishes it. "
            "SUPPORTED: the cited (or other provided) evidence states it. PARTIALLY_SUPPORTED: only part is shown. "
            "UNSUPPORTED: no evidence establishes it. CONTRADICTED: evidence says otherwise. General knowledge claims "
            "(repository_specific=false) can be SUPPORTED without evidence if they are standard and correct. Overall: "
            "FULLY_SUPPORTED if every repository-specific claim is SUPPORTED; UNSUPPORTED if most material claims are "
            "unsupported/contradicted; otherwise PARTIALLY_SUPPORTED. needs_more_evidence=true when unsupported claims "
            "could probably be verified by retrieving more repository content. feedback: concrete fix instructions.\n"
            + UNTRUSTED_POLICY)},
        {"role": "user", "content": f"Claims:\n{claim_text}\n\nEvidence:\n{evidence_blocks(evidence)}"},
    ]
