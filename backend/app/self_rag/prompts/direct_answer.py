"""Direct (no-retrieval) generation prompt."""
from __future__ import annotations

from .common import history_text

VERSION = "direct/1.0"


def build(question: str, history: list, repo_name: str, feedback: str = "", previous: str = "") -> list[dict]:
    revise = (f"\n\nRevise your previous answer using this reviewer feedback: {feedback}\nPrevious answer:\n{previous}"
              if feedback else "")
    return [
        {"role": "system", "content": (
            "You are CodeMind, a senior software engineering assistant. Answer this general software engineering "
            "question from your own knowledge, clearly and accurately, using Markdown and short code examples where "
            f"helpful. The user has the repository '{repo_name}' open, but you have NOT looked at it: do not make "
            "any claims about that repository's files, functions or behaviour and do not produce source citations. "
            "If the question actually needs repository details, say so briefly.")},
        {"role": "user", "content": f"Recent conversation:\n{history_text(history, 2000) or '(none)'}\n\nQuestion: {question}{revise}"},
    ]
