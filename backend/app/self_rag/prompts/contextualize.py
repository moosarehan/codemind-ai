"""Conversation contextualization prompt."""
from __future__ import annotations

from .common import history_text

VERSION = "contextualize/1.0"


def build(question: str, history: list, summary: str, repo_name: str) -> list[dict]:
    return [
        {"role": "system", "content": (
            "You rewrite the user's latest message into a standalone question for a codebase assistant that is "
            f"connected to the repository '{repo_name}'. Resolve pronouns and references (it, that function, those "
            "tests) using the conversation. Preserve the user's original intent, scope and any identifiers exactly. "
            "If the message is already standalone, return it unchanged. Do not answer the question.")},
        {"role": "user", "content": (
            f"Conversation summary (older turns): {summary or '(none)'}\n\nRecent conversation:\n"
            f"{history_text(history) or '(none)'}\n\nLatest user message: {question}")},
    ]
