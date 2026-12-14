"""Conversation summarization prompt (memory compaction)."""
from __future__ import annotations

from .common import history_text

VERSION = "summarize/1.0"


def build(previous_summary: str, messages: list) -> list[dict]:
    return [
        {"role": "system", "content": (
            "Update the running summary of a conversation about a code repository. Keep the topics discussed, "
            "files/functions/commits referenced and conclusions reached, in under 200 words. Do not add new facts.")},
        {"role": "user", "content": f"Previous summary: {previous_summary or '(none)'}\n\nNew turns:\n{history_text(messages, 6000)}"},
    ]
