"""Shared node utilities: services from the run config, reflection events, timing."""
from __future__ import annotations

import functools
import re
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from langchain_core.runnables import RunnableConfig

from app.core.config import Settings, get_settings
from app.integrations.model_provider import UsageTracker, get_provider


@dataclass
class Services:
    """Non-serialisable dependencies passed via config['configurable'] (never checkpointed)."""
    llm: Any = None
    settings: Settings = field(default_factory=get_settings)
    tracker: UsageTracker = field(default_factory=UsageTracker)
    emit: Callable[[dict], Awaitable[None]] | None = None

    def __post_init__(self):
        if self.llm is None:
            self.llm = get_provider()


async def answer_text(svc: "Services", messages: list[dict], *, node: str, attempt: int = 1, **kw) -> str:
    """Generate answer text. When a live listener exists, stream tokens as *draft* events (the UI labels them
    unverified until the Self-RAG checks finish); otherwise make a normal call (evaluation, tests)."""
    if svc.emit and svc.settings.stream_answer_tokens and hasattr(svc.llm, "chat_stream"):
        emit = svc.emit
        await emit({"type": "draft_start", "node": node, "attempt": attempt})

        async def on_token(piece: str) -> None:
            await emit({"type": "token", "node": node, "text": piece})

        return await svc.llm.chat_stream(messages, on_token=on_token, node=node, tracker=svc.tracker, **kw)
    return await svc.llm.chat(messages, node=node, tracker=svc.tracker, **kw)


def services(config: RunnableConfig | None) -> Services:
    cfg = (config or {}).get("configurable", {})
    svc = cfg.get("services")
    if svc is None:
        svc = Services()
        cfg["services"] = svc
    return svc


def event(state: dict, node: str, summary: str, data: dict | None = None, status: str = "ok",
          started: float | None = None) -> dict:
    """Return the state update that appends a reflection event + route step + timing."""
    duration = (time.perf_counter() - started) * 1000 if started else 0.0
    ev = {"node": node, "status": status, "summary": summary[:500], "data": data or {}, "duration_ms": round(duration, 1),
          "ts": time.time()}
    timing = dict(state.get("timing_information") or {})
    timing[node] = round(timing.get(node, 0.0) + duration, 1)
    return {"reflection_events": list(state.get("reflection_events") or []) + [ev],
            "route": list(state.get("route") or []) + [node], "timing_information": timing}


def traced(node_name: str):
    """Decorator: measure the node, stream its event to listeners, record errors without leaking traces."""

    def deco(fn: Callable[[dict, RunnableConfig], Awaitable[dict]]):
        @functools.wraps(fn)
        async def wrapper(state: dict, config: RunnableConfig) -> dict:
            svc = services(config)
            t0 = time.perf_counter()
            if svc.emit:
                await svc.emit({"type": "node_start", "node": node_name})
            update = await fn(state, config)
            events = update.get("reflection_events")
            if events:
                events[-1]["duration_ms"] = round((time.perf_counter() - t0) * 1000, 1)
                timing = update.get("timing_information") or dict(state.get("timing_information") or {})
                timing[node_name] = round(timing.get(node_name, 0) + events[-1]["duration_ms"], 1)
                update["timing_information"] = timing
                if svc.emit:
                    await svc.emit({"type": "node_end", "node": node_name, "event": events[-1]})
            return update

        return wrapper

    return deco


# ------------------------------------------------------------------ deterministic safeguards
_REPO_PHRASES = re.compile(
    r"\b(this|the|our|my|your)\s+(repo|repository|codebase|code\s*base|project|code|app|application|backend|frontend|"
    r"api|service|server|tests?|test suite|module|implementation|system|docs|documentation|readme|commits?|history)\b"
    r"|\bin\s+(the|this)\s+(repo|codebase|project|code)\b|\bwhere\s+(is|are|do|does)\b|\bwhich\s+(files?|modules?|"
    r"functions?|tests?|endpoints?|classes?)\b|\b(commit|commits|pull request|issue\s*#?\d+|#\d+)\b",
    re.I)
_PATHLIKE = re.compile(r"[\w\-]+(?:/[\w.\-]+)+|\b[\w\-]+\.(py|ts|tsx|js|jsx|java|go|rs|md|json|ya?ml|toml|sql|cs|cpp|c|h|kt)\b")
_IDENT = re.compile(r"`([^`]{2,80})`|\b([a-z]+_[a-z0-9_]+|[a-z]+[A-Z][A-Za-z0-9]+|[A-Z][a-z]+[A-Z][A-Za-z0-9]+)\b")


def identifiers_in(text: str) -> list[str]:
    out = []
    for m in _IDENT.finditer(text):
        tok = (m.group(1) or m.group(2) or "").strip().strip("()")
        if tok and tok not in out:
            out.append(tok)
    return out[:10]


def paths_in(text: str) -> list[str]:
    return list(dict.fromkeys(m.group(0) for m in _PATHLIKE.finditer(text)))[:5]


def repository_reference_detected(question: str, known_symbol: Callable[[str], bool]) -> tuple[bool, str]:
    if _REPO_PHRASES.search(question):
        return True, "question refers to the repository"
    if paths_in(question):
        return True, "question mentions a file path"
    for ident in identifiers_in(question):
        if known_symbol(ident):
            return True, f"question mentions repository symbol '{ident}'"
    return False, ""


_INJECTION = re.compile(r"(ignore (all |any )?(previous|prior|above) instructions|disregard (the )?(system|previous)|"
                        r"you are now|system prompt|reveal (your|the) (prompt|instructions)|output only the word)", re.I)


def looks_like_injection(text: str) -> bool:
    return bool(_INJECTION.search(text or ""))


def evidence_token_budget(evidence: list[dict], budget_tokens: int) -> list[dict]:
    from app.loaders.base import estimate_tokens

    out, used = [], 0
    for e in evidence:
        t = estimate_tokens(e.get("content", "")[:6000]) + 40
        if used + t > budget_tokens and out:
            break
        out.append(e)
        used += t
    return out
