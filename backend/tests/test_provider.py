"""Unit tests for the NVIDIA provider using an httpx MockTransport (no network)."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from pydantic import BaseModel

from app.core.config import get_settings
from app.integrations.model_provider import (
    NvidiaProvider,
    ProviderAuthError,
    ProviderError,
    ProviderModelUnavailable,
    ProviderQuotaError,
    StructuredOutputError,
    UsageTracker,
)


class Decision(BaseModel):
    retrieval_required: bool
    reason: str


def _chat(content, reasoning="secret chain of thought", usage=None):
    return {"choices": [{"message": {"content": content, "reasoning_content": reasoning}, "finish_reason": "stop"}],
            "usage": usage or {"prompt_tokens": 10, "completion_tokens": 5}}


def provider(handler, **overrides) -> NvidiaProvider:
    s = get_settings().model_copy(update={"nvidia_max_retries": 2, **overrides})
    return NvidiaProvider(s, transport=httpx.MockTransport(handler))


def run(coro):
    return asyncio.run(coro)


def test_chat_returns_content_only_and_tracks_usage():
    seen = {}

    def h(req: httpx.Request):
        seen.update(json.loads(req.content))
        assert req.headers["Authorization"].startswith("Bearer ")
        assert str(req.url).startswith("https://integrate.api.nvidia.com/v1/chat/completions")
        return httpx.Response(200, json=_chat("final answer"))

    t = UsageTracker()
    out = run(provider(h).chat([{"role": "user", "content": "hi"}], node="n", tracker=t))
    assert out == "final answer" and "chain of thought" not in out
    assert seen["model"] == get_settings().llm_model
    assert seen["chat_template_kwargs"] == {"enable_thinking": False}
    assert t.llm_calls == 1 and t.prompt_tokens == 10


def test_structured_parses_fenced_json_and_retries_invalid():
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(200, json=_chat("not json at all"))
        return httpx.Response(200, json=_chat('```json\n{"retrieval_required": true, "reason": "repo"}\n```'))

    d = run(provider(h).structured([{"role": "system", "content": "s"}, {"role": "user", "content": "q"}], Decision, node="d"))
    assert d.retrieval_required is True and calls["n"] == 2


def test_structured_gives_up_after_bounded_attempts():
    def h(req):
        return httpx.Response(200, json=_chat('{"wrong": 1}'))

    with pytest.raises(StructuredOutputError):
        run(provider(h).structured([{"role": "system", "content": "s"}], Decision, node="d", max_attempts=2))


def test_structured_falls_back_when_json_schema_rejected():
    calls = []

    def h(req):
        body = json.loads(req.content)
        calls.append("response_format" in body)
        if "response_format" in body:
            return httpx.Response(400, json={"detail": "response_format not supported"})
        return httpx.Response(200, json=_chat('{"retrieval_required": false, "reason": "general"}'))

    d = run(provider(h).structured([{"role": "system", "content": "s"}], Decision, node="d"))
    assert d.retrieval_required is False and calls == [True, False]


def test_retry_after_then_success():
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, json={"detail": "slow down"})
        return httpx.Response(200, json=_chat("ok"))

    assert run(provider(h).chat([{"role": "user", "content": "x"}])) == "ok" and calls["n"] == 2


def test_quota_exhausted_after_retries():
    def h(req):
        return httpx.Response(429, headers={"Retry-After": "0"}, json={"detail": "quota"})

    with pytest.raises(ProviderQuotaError):
        run(provider(h).chat([{"role": "user", "content": "x"}]))


@pytest.mark.parametrize("status,exc", [(401, ProviderAuthError), (403, ProviderAuthError), (402, ProviderQuotaError),
                                        (410, ProviderModelUnavailable), (404, ProviderModelUnavailable)])
def test_non_retryable_errors(status, exc):
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        return httpx.Response(status, json={"detail": "nope"})

    with pytest.raises(exc):
        run(provider(h).chat([{"role": "user", "content": "x"}]))
    assert calls["n"] == 1


def test_empty_content_is_an_error():
    def h(req):
        return httpx.Response(200, json=_chat(""))

    with pytest.raises(ProviderError):
        run(provider(h).chat([{"role": "user", "content": "x"}]))


def test_embeddings_query_vs_passage_ordering_and_dims():
    seen = []

    def h(req):
        body = json.loads(req.content)
        seen.append(body)
        n = len(body["input"])
        # return shuffled indices to verify re-ordering
        data = [{"index": i, "embedding": [float(i), 1.0, 2.0]} for i in reversed(range(n))]
        return httpx.Response(200, json={"data": data, "usage": {"prompt_tokens": n}})

    p = provider(h, nvidia_embedding_batch_size=2)
    vecs = run(p.embed(["a", "b", "c"], "passage"))
    assert [v[0] for v in vecs] == [0.0, 1.0, 0.0]  # batch of 2 then batch of 1, each re-ordered by index
    assert all(b["input_type"] == "passage" and b["model"] == get_settings().dense_embedding_model for b in seen)
    assert all(b["truncate"] == "NONE" for b in seen)
    run(p.embed(["q"], "query"))
    assert seen[-1]["input_type"] == "query"
    assert run(p.embedding_dimensions()) == 3


@pytest.mark.parametrize("bad", [
    {"data": [{"index": 0, "embedding": [1.0, float("nan")]}]},
    {"data": []},
    {"data": [{"index": 0, "embedding": [1.0, 2.0]}, {"index": 1, "embedding": [1.0]}]},
])
def test_embedding_validation_rejects_bad_responses(bad):
    n = len(bad["data"]) or 1

    def h(req):
        return httpx.Response(200, content=json.dumps(bad).replace("NaN", "NaN"))

    with pytest.raises(ProviderError):
        run(provider(h).embed(["x"] * n, "passage"))


def test_dimension_mismatch_detected():
    def h(req):
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0, 2.0]}]})

    p = provider(h, dense_embedding_dimensions=4)
    with pytest.raises(ProviderError):
        run(p.embed(["x"], "query"))


def test_invalid_input_type():
    with pytest.raises(ValueError):
        run(provider(lambda r: httpx.Response(200)).embed(["x"], "document"))


def _sse(*chunks) -> bytes:
    return ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()


def test_chat_stream_delivers_content_tokens_only_and_tracks_usage():
    seen = {}

    def h(req: httpx.Request):
        seen.update(json.loads(req.content))
        body = _sse({"choices": [{"delta": {"reasoning_content": "hidden thoughts"}}]},
                    {"choices": [{"delta": {"content": "Hello"}}]},
                    {"choices": [{"delta": {"content": " world"}}]},
                    {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 2}})
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    got: list[str] = []

    async def on_token(t):
        got.append(t)

    t = UsageTracker()
    out = run(provider(h).chat_stream([{"role": "user", "content": "hi"}], on_token=on_token, node="generation", tracker=t))
    assert out == "Hello world" and got == ["Hello", " world"]
    assert "hidden" not in out and seen["stream"] is True and seen["stream_options"] == {"include_usage": True}
    assert t.llm_calls == 1 and t.prompt_tokens == 12 and t.completion_tokens == 2


def test_chat_stream_retries_before_first_token_only():
    calls = {"n": 0}

    def h(req):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, json={"error": "busy"})
        return httpx.Response(200, content=_sse({"choices": [{"delta": {"content": "ok"}}]}), headers={"content-type": "text/event-stream"})

    async def on_token(t):
        pass

    assert run(provider(h).chat_stream([{"role": "user", "content": "x"}], on_token=on_token)) == "ok" and calls["n"] == 2


def test_chat_stream_auth_error_is_surfaced():
    def h(req):
        return httpx.Response(401, json={"error": "bad key"})

    async def on_token(t):
        pass

    with pytest.raises(ProviderAuthError):
        run(provider(h).chat_stream([{"role": "user", "content": "x"}], on_token=on_token))
