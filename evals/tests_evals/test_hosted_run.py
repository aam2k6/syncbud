"""D-039: hosted eval runs count calls by model, stop before the daily quota, never use local."""

from __future__ import annotations

from typing import Any

import pytest
from syncbud_core.llm.usage import CUTOFF, window_key

from evals.harness import CountingTransport, build_router, hosted_headroom


class _Echo:
    async def complete(self, req: Any) -> str:
        return "ok"


class _Req:
    def __init__(self, model: str) -> None:
        self.model = model


async def test_D_039_counting_transport_counts_calls_by_model() -> None:
    t = CountingTransport(_Echo())
    for m in ["groq/a", "groq/a", "cloudflare/b"]:
        await t.complete(_Req(m))
    assert t.take() == {"groq/a": 2, "cloudflare/b": 1}
    assert t.take() == {}


async def test_D_039_strong_mode_is_gpt_oss_120b_only_without_local_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "t")  # Cloudflare's own name for the key
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    monkeypatch.delenv("CLOUDFLARE_API_KEY", raising=False)
    router, _ = build_router("ollama_chat/m", "replay", "strong")
    assert [p.name for p in router.config.hosted] == ["groq-oss120", "cf-oss120"]
    assert router.config.ollama_url == "http://127.0.0.1:9"  # local is unreachable on purpose
    full = sum(int(p.rpd * CUTOFF) for p in router.config.hosted)
    assert await hosted_headroom(router) == full
    key, ttl = window_key("groq-oss120", "day")
    await router.usage.incr(key, ttl)
    assert await hosted_headroom(router) == full - 1
