"""Query rewriting prompt (uses sufficiency / grounding / usefulness feedback)."""
from __future__ import annotations

VERSION = "rewrite/1.0"


def build(question: str, previous_queries: list[str], missing: list[str], feedback: str, known_paths: list[str],
          known_symbols: list[str]) -> list[dict]:
    return [
        {"role": "system", "content": (
            "Earlier retrieval did not find enough evidence. Write NEW, different retrieval requests that target the "
            "missing information: use alternative terminology, exact identifiers, likely file paths, narrower "
            "source_types, dependency names, error identifiers or commit references. Do not repeat previous queries. "
            "Enable git history, issues or dependency analysis only if the missing information needs them.")},
        {"role": "user", "content": (
            f"Question: {question}\nPrevious queries: {previous_queries}\nMissing information: {missing}\n"
            f"Reviewer feedback: {feedback or '(none)'}\nFiles seen so far: {known_paths[:30]}\n"
            f"Symbols seen so far: {known_symbols[:30]}")},
    ]
