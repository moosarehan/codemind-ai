"""Answer regeneration prompt (revision driven by ISSUP/ISUSE feedback)."""
from __future__ import annotations

from .common import UNTRUSTED_POLICY, evidence_blocks
from .grounded_answer import RULES

VERSION = "regenerate/1.1"


def build(question: str, previous_answer: str, evidence: list[dict], unsupported: list[dict], feedback: str,
          repo_name: str) -> list[dict]:
    issues = "\n".join(f"- {u.get('text')} -> {u.get('status')}: {u.get('explanation', '')}" for u in unsupported) or "(none)"
    return [
        {"role": "system", "content": (
            f"You are revising an answer about the repository '{repo_name}' after automated review.\n{RULES}\n"
            "Revision instructions: remove or correct every claim listed as unsupported or contradicted unless the "
            "evidence clearly establishes it; fix invalid citations; address the usefulness feedback using only the "
            "evidence; keep everything that was supported. Do not mention the review process.\n" + UNTRUSTED_POLICY)},
        {"role": "user", "content": (
            f"Question: {question}\n\nPrevious answer:\n{previous_answer}\n\nProblems found:\n{issues}\n\n"
            f"Reviewer feedback: {feedback or '(none)'}\n\nEvidence:\n{evidence_blocks(evidence)}")},
    ]
