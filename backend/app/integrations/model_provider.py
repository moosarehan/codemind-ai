"""NVIDIA-hosted model provider (text generation + dense embeddings).

* All requests go to the configured NVIDIA base URL; there is no fallback to any other provider.
* Bounded timeouts, exponential backoff with jitter, ``Retry-After`` support, a concurrency
  semaphore and an optional requests-per-minute limiter.
* Authentication (401/403) and quota (402/429 after retries) failures are surfaced as typed
  errors so the API and the worker can report them clearly.
* Final answer text is read from ``message.content`` only. Provider reasoning fields such as
  ``reasoning_content`` are discarded and never returned to callers or users.
* Structured outputs use ``response_format: json_schema`` (verified to work on the hosted
  endpoint); if the endpoint rejects it we fall back to JSON-only prompting. Either way the
  result is validated with Pydantic, with bounded re-asks on invalid JSON.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable

import asyncio
import json
import math
import random
import re
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Sequence, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

log = get_logger(__name__)
T = TypeVar("T", bound=BaseModel)


class ProviderError(RuntimeError):
    """Generic, possibly transient provider failure."""

    transient = True


class ProviderAuthError(ProviderError):
    transient = False


class ProviderQuotaError(ProviderError):
    transient = False


class ProviderModelUnavailable(ProviderError):
    transient = False


class StructuredOutputError(ProviderError):
    transient = False


@dataclass
class LLMCall:
    node: str
    model: str
    kind: str  # chat | embedding
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    ok: bool = True


@dataclass
class UsageTracker:
    calls: list[LLMCall] = field(default_factory=list)

    def add(self, call: LLMCall) -> None:
        self.calls.append(call)

    @property
    def llm_calls(self) -> int:
        return sum(1 for c in self.calls if c.kind == "chat")

    @property
    def embedding_calls(self) -> int:
        return sum(1 for c in self.calls if c.kind == "embedding")

    @property
    def prompt_tokens(self) -> int:
        return sum(c.prompt_tokens for c in self.calls)

    @property
    def completion_tokens(self) -> int:
        return sum(c.completion_tokens for c in self.calls)

    def summary(self) -> dict[str, Any]:
        by_node: dict[str, dict[str, float]] = {}
        for c in self.calls:
            n = by_node.setdefault(c.node, {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0.0})
            n["calls"] += 1
            n["prompt_tokens"] += c.prompt_tokens
            n["completion_tokens"] += c.completion_tokens
            n["latency_ms"] += c.latency_ms
        return {
            "llm_calls": self.llm_calls,
            "embedding_calls": self.embedding_calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "by_node": by_node,
        }


class _RateLimiter:
    """Sliding-window requests-per-minute limiter (per process)."""

    def __init__(self, rpm: int | None):
        self.rpm = rpm
        self._times: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        if not self.rpm:
            return
        async with self._lock:
            while True:
                now = time.monotonic()
                while self._times and now - self._times[0] > 60:
                    self._times.popleft()
                if len(self._times) < self.rpm:
                    self._times.append(now)
                    return
                await asyncio.sleep(60 - (now - self._times[0]) + 0.05)


def _extract_json(text: str) -> Any:
    """Parse JSON from model content, tolerating code fences or leading prose."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
        if start < 0:
            raise
        dec = json.JSONDecoder()
        obj, _ = dec.raw_decode(text[start:])
        return obj


def _strict_schema(model: type[BaseModel]) -> dict:
    schema = model.model_json_schema()
    return schema


class NvidiaProvider:
    def __init__(self, settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.s = settings or get_settings()
        if not self.s.nvidia_api_key:
            raise ProviderAuthError("NVIDIA_API_KEY is not configured on the backend.")
        self._transport = transport
        self._clients: dict[int, httpx.AsyncClient] = {}
        self._sems: dict[int, asyncio.Semaphore] = {}
        self._limiters: dict[int, _RateLimiter] = {}
        self._json_schema_supported = True
        self._dims: int | None = self.s.dense_embedding_dimensions

    # httpx clients/semaphores are bound to an event loop; keep one per loop so the provider can
    # be shared by the API (one loop) and by scripts/workers that call asyncio.run repeatedly.
    def _loop_key(self) -> int:
        return id(asyncio.get_running_loop())

    def _client(self) -> httpx.AsyncClient:
        k = self._loop_key()
        c = self._clients.get(k)
        if c is None or c.is_closed:
            c = httpx.AsyncClient(
                base_url=self.s.nvidia_base_url.rstrip("/"),
                timeout=httpx.Timeout(self.s.nvidia_request_timeout_seconds, connect=15),
                headers={"Authorization": f"Bearer {self.s.nvidia_api_key}", "Accept": "application/json"},
                transport=self._transport,
            )
            self._clients[k] = c
            self._sems[k] = asyncio.Semaphore(max(1, self.s.nvidia_max_concurrent_requests))
            self._limiters[k] = _RateLimiter(self.s.nvidia_requests_per_minute)
        return c

    async def aclose(self) -> None:
        k = self._loop_key()
        c = self._clients.pop(k, None)
        if c is not None:
            await c.aclose()

    # ------------------------------------------------------------------ HTTP core
    async def _post(self, path: str, payload: dict) -> dict:
        client = self._client()
        k = self._loop_key()
        sem, limiter = self._sems[k], self._limiters[k]
        attempts = self.s.nvidia_max_retries + 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            await limiter.acquire()
            try:
                async with sem:
                    resp = await client.post(path, json=payload)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = ProviderError(f"NVIDIA request failed: {type(exc).__name__}")
                await self._backoff(attempt, None)
                continue
            if resp.status_code == 200:
                try:
                    return resp.json()
                except ValueError as exc:
                    last_exc = ProviderError("NVIDIA returned a non-JSON response")
                    await self._backoff(attempt, None)
                    continue
            detail = _safe_detail(resp)
            if resp.status_code in (401, 403):
                raise ProviderAuthError(f"NVIDIA authentication failed ({resp.status_code}): {detail}")
            if resp.status_code == 402:
                raise ProviderQuotaError(f"NVIDIA quota/credits exhausted: {detail}")
            if resp.status_code in (404, 410):
                raise ProviderModelUnavailable(f"NVIDIA model unavailable ({resp.status_code}): {detail}")
            if resp.status_code == 429 or resp.status_code >= 500:
                last_exc = (ProviderQuotaError if resp.status_code == 429 else ProviderError)(
                    f"NVIDIA returned {resp.status_code}: {detail}")
                if attempt < attempts - 1:
                    await self._backoff(attempt, resp.headers.get("Retry-After"))
                    continue
                if resp.status_code == 429:
                    raise ProviderQuotaError(f"NVIDIA rate limit/quota exceeded after {attempts} attempts: {detail}")
                break
            # Other 4xx: not retryable
            err = ProviderError(f"NVIDIA rejected the request ({resp.status_code}): {detail}")
            err.transient = False
            err.status_code = resp.status_code  # type: ignore[attr-defined]
            raise err
        raise last_exc or ProviderError("NVIDIA request failed")

    @staticmethod
    async def _backoff(attempt: int, retry_after: str | None) -> None:
        delay = None
        if retry_after:
            try:
                delay = min(float(retry_after), 60.0)
            except ValueError:
                delay = None
        if delay is None:
            delay = min(30.0, (2 ** attempt)) + random.uniform(0, 0.75)
        await asyncio.sleep(delay)

    # ------------------------------------------------------------------ chat
    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        node: str = "unknown",
        tracker: UsageTracker | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict | None = None,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.s.llm_model,
            "messages": messages,
            "temperature": self.s.llm_temperature if temperature is None else temperature,
            "max_tokens": max_tokens or self.s.llm_max_output_tokens,
            "chat_template_kwargs": {"enable_thinking": bool(self.s.llm_enable_thinking)},
        }
        if response_format:
            payload["response_format"] = response_format
        t0 = time.perf_counter()
        ok = False
        usage: dict = {}
        try:
            data = await self._post("/chat/completions", payload)
            usage = data.get("usage") or {}
            choices = data.get("choices") or []
            if not choices:
                raise ProviderError("NVIDIA chat response contained no choices")
            msg = choices[0].get("message") or {}
            # Only the final answer content is used; reasoning_content is intentionally ignored.
            content = msg.get("content")
            if content is None or (isinstance(content, str) and not content.strip()):
                finish = choices[0].get("finish_reason")
                raise ProviderError(f"NVIDIA chat response had empty content (finish_reason={finish})")
            ok = True
            return content if isinstance(content, str) else json.dumps(content)
        finally:
            if tracker is not None:
                tracker.add(LLMCall(node=node, model=self.s.llm_model, kind="chat",
                                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                                    completion_tokens=int(usage.get("completion_tokens") or 0),
                                    latency_ms=(time.perf_counter() - t0) * 1000, ok=ok))

    async def chat_stream(
        self,
        messages: list[dict[str, str]],
        *,
        on_token: Callable[[str], Awaitable[None]],
        node: str = "unknown",
        tracker: UsageTracker | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """Streaming chat completion (``stream: true``). Each ``delta.content`` piece is passed to ``on_token``;
        provider reasoning deltas are ignored. Transient failures are retried only before the first token arrives,
        so a caller never sees duplicated text. Returns the full answer text."""
        payload: dict[str, Any] = {
            "model": self.s.llm_model,
            "messages": messages,
            "temperature": self.s.llm_temperature if temperature is None else temperature,
            "max_tokens": max_tokens or self.s.llm_max_output_tokens,
            "chat_template_kwargs": {"enable_thinking": bool(self.s.llm_enable_thinking)},
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        client = self._client()
        k = self._loop_key()
        sem, limiter = self._sems[k], self._limiters[k]
        attempts = self.s.nvidia_max_retries + 1
        t0 = time.perf_counter()
        usage: dict = {}
        parts: list[str] = []
        ok = False
        last_exc: Exception | None = None
        try:
            for attempt in range(attempts):
                await limiter.acquire()
                try:
                    async with sem, client.stream("POST", "/chat/completions", json=payload) as resp:
                        if resp.status_code != 200:
                            body = await resp.aread()
                            detail = _safe_detail(httpx.Response(resp.status_code, content=body))
                            if resp.status_code in (401, 403):
                                raise ProviderAuthError(f"NVIDIA authentication failed ({resp.status_code}): {detail}")
                            if resp.status_code == 402:
                                raise ProviderQuotaError(f"NVIDIA quota/credits exhausted: {detail}")
                            if resp.status_code in (404, 410):
                                raise ProviderModelUnavailable(f"NVIDIA model unavailable ({resp.status_code}): {detail}")
                            last_exc = ProviderError(f"NVIDIA returned {resp.status_code}: {detail}")
                            if resp.status_code == 429 or resp.status_code >= 500:
                                await self._backoff(attempt, resp.headers.get("Retry-After"))
                                continue
                            raise last_exc
                        async for line in resp.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data)
                            except ValueError:
                                continue
                            if chunk.get("usage"):
                                usage = chunk["usage"]
                            for ch in chunk.get("choices") or []:
                                piece = (ch.get("delta") or {}).get("content")  # reasoning deltas are ignored
                                if piece:
                                    parts.append(piece)
                                    await on_token(piece)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_exc = ProviderError(f"NVIDIA stream failed: {type(exc).__name__}")
                    if parts:  # tokens already delivered: do not restart and duplicate text
                        raise last_exc from exc
                    await self._backoff(attempt, None)
                    continue
                text = "".join(parts)
                if not text.strip():
                    raise ProviderError("NVIDIA streamed an empty answer")
                ok = True
                return text
            raise last_exc or ProviderError("NVIDIA request failed")
        finally:
            if tracker is not None:
                tracker.add(LLMCall(node=node, model=self.s.llm_model, kind="chat",
                                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                                    completion_tokens=int(usage.get("completion_tokens") or 0),
                                    latency_ms=(time.perf_counter() - t0) * 1000, ok=ok))

    async def structured(
        self,
        messages: list[dict[str, str]],
        schema: type[T],
        *,
        node: str,
        tracker: UsageTracker | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        max_attempts: int = 3,
    ) -> T:
        """Return a validated Pydantic object; re-asks with the validation error on failure."""
        temperature = self.s.llm_reflection_temperature if temperature is None else temperature
        convo = list(messages)
        schema_json = json.dumps(_strict_schema(schema))
        convo[0] = {
            "role": convo[0]["role"],
            "content": convo[0]["content"] + "\n\nRespond with a single JSON object only, matching this JSON schema:\n" + schema_json,
        }
        last_err: str | None = None
        for attempt in range(max_attempts):
            rf = None
            if self._json_schema_supported:
                rf = {"type": "json_schema", "json_schema": {"name": schema.__name__, "schema": _strict_schema(schema)}}
            try:
                text = await self.chat(convo, node=node, tracker=tracker, temperature=temperature,
                                       max_tokens=max_tokens, response_format=rf)
            except ProviderError as exc:
                if getattr(exc, "status_code", None) == 400 and self._json_schema_supported:
                    log.warning("Endpoint rejected response_format json_schema; falling back to JSON prompting")
                    self._json_schema_supported = False
                    continue
                raise
            try:
                return schema.model_validate(_extract_json(text))
            except (ValueError, ValidationError) as exc:
                last_err = str(exc)[:800]
                convo = convo + [
                    {"role": "assistant", "content": text[:4000]},
                    {"role": "user", "content": f"That output was invalid: {last_err}\nReturn only a corrected JSON object."},
                ]
        raise StructuredOutputError(f"{node}: model did not return valid {schema.__name__} after {max_attempts} attempts: {last_err}")

    # ------------------------------------------------------------------ embeddings
    async def embed(
        self,
        texts: Sequence[str],
        input_type: str,
        *,
        tracker: UsageTracker | None = None,
        node: str = "embedding",
    ) -> list[list[float]]:
        if input_type not in ("passage", "query"):
            raise ValueError("input_type must be 'passage' or 'query'")
        if not texts:
            return []
        bs = max(1, self.s.nvidia_embedding_batch_size)
        batches = [list(texts[i:i + bs]) for i in range(0, len(texts), bs)]
        # Batches run concurrently; _post's semaphore caps in-flight requests at NVIDIA_MAX_CONCURRENT_REQUESTS and
        # the rate limiter enforces NVIDIA_REQUESTS_PER_MINUTE. Order is preserved by gather().
        results = await asyncio.gather(*(self._embed_batch(b, input_type, tracker, node) for b in batches))
        return [v for r in results for v in r]

    async def _embed_batch(self, batch: list[str], input_type: str, tracker: UsageTracker | None, node: str) -> list[list[float]]:
        payload: dict[str, Any] = {
            "model": self.s.dense_embedding_model,
            "input": batch,
            "input_type": input_type,
            "encoding_format": "float",
            "truncate": "NONE",  # never silently truncate; oversized chunks must be split upstream
        }
        if self.s.dense_embedding_dimensions:
            payload["dimensions"] = self.s.dense_embedding_dimensions
        t0 = time.perf_counter()
        ok = False
        usage: dict = {}
        try:
            data = await self._post("/embeddings", payload)
            usage = data.get("usage") or {}
            vectors = self._validate_embeddings(data, len(batch))
            ok = True
            return vectors
        finally:
            if tracker is not None:
                tracker.add(LLMCall(node=node, model=self.s.dense_embedding_model, kind="embedding",
                                    prompt_tokens=int(usage.get("prompt_tokens") or 0),
                                    latency_ms=(time.perf_counter() - t0) * 1000, ok=ok))

    def _validate_embeddings(self, data: dict, expected: int) -> list[list[float]]:
        items = data.get("data")
        if not isinstance(items, list) or len(items) != expected:
            raise ProviderError(f"Embedding response incomplete: expected {expected}, got {len(items) if isinstance(items, list) else 'none'}")
        by_index: dict[int, list[float]] = {}
        for pos, item in enumerate(items):
            idx = item.get("index", pos)
            vec = item.get("embedding")
            if not isinstance(vec, list) or not vec:
                raise ProviderError("Embedding response contained an empty vector")
            if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vec):
                raise ProviderError("Embedding response contained non-finite values")
            by_index[int(idx)] = [float(v) for v in vec]
        if sorted(by_index) != list(range(expected)):
            raise ProviderError("Embedding response indices do not match the request ordering")
        vectors = [by_index[i] for i in range(expected)]
        dims = {len(v) for v in vectors}
        if len(dims) != 1:
            raise ProviderError("Embedding response vectors have inconsistent dimensions")
        d = dims.pop()
        if self._dims is not None and d != self._dims:
            raise ProviderError(f"Embedding dimension mismatch: expected {self._dims}, got {d}")
        self._dims = d
        return vectors

    async def embedding_dimensions(self) -> int:
        """Preflight request to discover (and cache) the dense vector dimension."""
        if self._dims is None:
            await self.embed(["dimension preflight"], "query", node="preflight")
        assert self._dims is not None
        return self._dims


def _safe_detail(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        detail = data.get("detail") or data.get("error") or data.get("message") or data
        if isinstance(detail, dict):
            detail = detail.get("message") or json.dumps(detail)[:300]
        return str(detail)[:500]
    except ValueError:
        return resp.text[:300]


_provider: NvidiaProvider | None = None


def get_provider() -> NvidiaProvider:
    global _provider
    if _provider is None:
        _provider = NvidiaProvider()
    return _provider


def set_provider(provider: Any) -> None:
    """Tests may install a deterministic fake provider."""
    global _provider
    _provider = provider
