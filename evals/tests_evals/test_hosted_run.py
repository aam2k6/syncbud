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
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    import evals.harness

    monkeypatch.setattr(evals.harness, "USAGE_DIR", tmp_path)  # never the real daily counts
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


async def test_D_039_daily_counts_persist_per_utc_date_and_are_shared(tmp_path: Any) -> None:
    from syncbud_core.llm.usage import FileUsageStore

    now = 1_797_984_000.0 + 3600  # 2026-12-23 01:00 UTC
    key, ttl = window_key("groq-oss120", "day", now)
    a, b = FileUsageStore(tmp_path), FileUsageStore(tmp_path)  # two runs, or a restart
    assert await a.incr(key, ttl) == 1
    assert await b.incr(key, ttl) == 2
    assert await FileUsageStore(tmp_path).get(key) == 2
    assert (tmp_path / "2026-12-23.json").exists()
    minute, mttl = window_key("groq-oss120", "minute", now)
    await a.incr(minute, mttl)
    assert await b.get(minute) == 0  # minute pacing stays per process


async def test_D_039_cassette_replays_use_no_quota(tmp_path: Any) -> None:
    from syncbud_core.llm.cassette import Cassette, CassetteTransport, chat_key
    from syncbud_core.llm.transport import ChatRequest

    req = ChatRequest(
        model="groq/m", messages=[{"role": "user", "content": "x"}], schema_name="S", json_schema={}
    )
    cas = Cassette(tmp_path / "c.json", "auto")
    cas.put(chat_key(req), {"schema": "S", "model": "groq/m", "text": "{}"})
    t = CountingTransport(CassetteTransport(None, cas))
    reply = await t.complete(req)
    assert reply.replayed and t.take() == {"replayed": 1}
