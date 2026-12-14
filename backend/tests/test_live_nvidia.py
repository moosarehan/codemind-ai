"""LIVE integration tests against the real NVIDIA endpoints (pytest -m live).

These use the configured NVIDIA_API_KEY and count against account limits. They are skipped (not
passed) when no real key is configured."""
from __future__ import annotations

import asyncio
import math
import os

import pytest
from pydantic import BaseModel

from app.core.config import get_settings
from app.integrations.model_provider import NvidiaProvider, UsageTracker

pytestmark = pytest.mark.live


def _provider():
    key = os.environ.get("CODEMIND_LIVE_NVIDIA_KEY") or ""
    if not key:
        from dotenv import dotenv_values

        key = dotenv_values(get_settings().project_root / ".env").get("NVIDIA_API_KEY") or ""
    if not key.startswith("nvapi-") or "placeholder" in key:
        pytest.skip("No real NVIDIA_API_KEY configured")
    return NvidiaProvider(get_settings().model_copy(update={"nvidia_api_key": key}))


class YesNo(BaseModel):
    answer: bool
    reason: str


def test_live_chat_structured_output():
    p = _provider()
    t = UsageTracker()
    out = asyncio.run(p.structured([{"role": "system", "content": "Answer truthfully."},
                                    {"role": "user", "content": "Is Python dynamically typed?"}], YesNo, node="live", tracker=t))
    assert out.answer is True and t.llm_calls >= 1 and t.prompt_tokens > 0


def test_live_embeddings_query_passage_dimensions():
    p = _provider()
    q, = asyncio.run(p.embed(["where is the login function"], "query"))
    ps = asyncio.run(p.embed(["def login(user, password): ...", "def render_chart(data): ..."], "passage"))
    assert len(q) == len(ps[0]) == len(ps[1]) == asyncio.run(p.embedding_dimensions())
    assert all(math.isfinite(x) for x in q)

    def cos(a, b):
        return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))

    assert cos(q, ps[0]) > cos(q, ps[1])  # semantic retrieval works query->passage
