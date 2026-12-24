"""FR-HOB-10 seed pre-warming, with rule-6 progress, budget and stall handling."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from syncbud_core.profiler import prewarm
from syncbud_core.profiler.seeds import Seed

from .test_profiler_pipeline import Setup

SEEDS = {"games": {"label": "Games", "hobbies": []}}
TWO = [Seed("Chess", "Q718", "chess", "strategy board game"), Seed("Go (game)", "Q11413", "go", "")]


@pytest.fixture(autouse=True)
def two_seeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(prewarm, "load", lambda: SEEDS)
    monkeypatch.setattr(prewarm, "seeds", lambda cat: TWO)


def deps(s: Setup) -> Any:
    d = s.deps()

    async def page(http: Any, title: str) -> Any:
        return await s.article(http, "Q0")

    d.page = page
    return d


async def test_FR_HOB_10_seeds_are_warmed_once_then_kept_and_stale_ones_refreshed() -> None:
    s = Setup("Q718")
    lines: list[str] = []
    first = await prewarm.prewarm(deps(s), 3600, report=lines.append)
    assert first == {"ready": 2}
    assert any("2/2 seeds" in x and "ETA" in x for x in lines)
    calls = s.model.calls
    assert await prewarm.prewarm(deps(s), 3600, report=lines.append) == {"kept": 2}
    assert s.model.calls == calls  # nothing extracted twice
    old = datetime.now(UTC) - timedelta(days=31)
    s.cache.schemas = [
        type(x)(x.id, x.node_id, x.version, x.lean, x.schema, old) for x in s.cache.schemas
    ]
    assert await prewarm.prewarm(deps(s), 3600, report=lines.append) == {"refreshed": 2}
    nodes = [n for n in s.cache.nodes.values() if n.depth == 1]
    assert sorted(n.qid or "" for n in nodes) == ["Q11413", "Q718"]  # one node per item


async def test_rule_6_budget_carries_seeds_over_and_a_stall_fails_loudly() -> None:
    t = iter([0.0, 0.0, 10.0, 10.0, 999.0, 999.0])
    got = await prewarm.prewarm(deps(Setup("Q1")), 100, clock=lambda: next(t), report=print)
    assert got["left_for_next_run"] == 1 and got["ready"] == 1

    s = Setup("Q1")
    d = deps(s)

    async def down(http: Any, title: str) -> Any:
        raise ConnectionError("wikipedia unreachable")

    d.page = down
    clock = iter([0.0, 0.0, 5.0, 2000.0])
    with pytest.raises(prewarm.PrewarmStalledError, match="no seed finished"):
        await prewarm.prewarm(d, 99_999, clock=lambda: next(clock), report=print)


async def test_D_069_prewarm_paces_wikimedia_calls_and_backs_off_after_429(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    req = httpx.Request("GET", "https://www.wikidata.org/w/api.php")
    results: list[Any] = [
        "ready",
        httpx.HTTPStatusError("429", request=req, response=httpx.Response(429, request=req)),
    ]

    async def warm(deps: Any, seed: Any, cat: str) -> str:
        r = results.pop(0)
        if isinstance(r, Exception):
            raise r
        return str(r)

    monkeypatch.setattr(prewarm, "warm", warm)
    slept: list[float] = []

    async def sleep(s: float) -> None:
        slept.append(s)

    got = await prewarm.prewarm(deps(Setup("Q718")), 3600, report=lambda _: None, sleep=sleep)
    assert got == {"ready": 1, "error": 1}
    assert slept == [prewarm.PAUSE_S, prewarm.BACKOFF_S]


async def test_D_084_a_schema_without_exact_source_quotes_is_rebuilt_by_prewarm_only() -> None:
    from syncbud_core.profiler import sources

    s = Setup("Q718")
    assert await prewarm.prewarm(deps(s), 3600, report=lambda _: None) == {"ready": 2}
    assert all(sources.quoted(x.schema) for x in s.cache.schemas)

    def unquote(schema: dict[str, Any]) -> dict[str, Any]:
        els = [
            {
                **e,
                "citations": [{k: v for k, v in c.items() if k != "quote"} for c in e["citations"]],
            }
            for e in schema["elements"]
        ]
        return {**schema, "elements": els}

    s.cache.schemas = [
        type(x)(x.id, x.node_id, x.version, x.lean, unquote(x.schema), x.fetched_at)
        for x in s.cache.schemas
    ]
    assert not any(sources.quoted(x.schema) for x in s.cache.schemas)
    assert await prewarm.prewarm(deps(s), 3600, report=lambda _: None) == {"refreshed": 2}
    latest = {x.node_id: x for x in s.cache.schemas}  # the newest per node
    assert all(sources.quoted(x.schema) for x in latest.values())
