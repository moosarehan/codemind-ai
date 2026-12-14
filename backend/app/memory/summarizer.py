"""Bounded conversation summarization: older turns are folded into a running summary once the
history grows beyond a threshold; recent turns are kept verbatim for contextualization."""
from __future__ import annotations

SUMMARIZE_AFTER = 12  # messages before the current question


async def maybe_summarize(svc, previous_summary: str, history: list, keep_recent: int) -> str:
    if len(history) <= SUMMARIZE_AFTER:
        return previous_summary
    older = history[:-keep_recent]
    # only (re)summarize when a new block of turns has aged out, to bound summarization calls
    if len(older) % 6 != 0 and previous_summary:
        return previous_summary
    from app.self_rag.prompts import summarize as P
    from app.self_rag.schemas import ConversationSummary

    try:
        out = await svc.llm.structured(P.build(previous_summary, older[-12:]), ConversationSummary,
                                       node="conversation_summary", tracker=svc.tracker, max_tokens=400)
        return out.summary[:2000]
    except Exception:
        return previous_summary
