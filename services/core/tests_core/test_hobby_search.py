"""FR-HOB-3 / NFR-PERF-6: typeahead over seeds, then Wikidata, cached and time-boxed."""

from __future__ import annotations

import asyncio
import pathlib
import re

import fakeredis
import httpx
import pytest
from syncbud_core.profiler import search

WD = [
    {"id": "Q718", "label": "chess", "description": "strategy board game"},  # also a seed
    {"id": "Q1", "label": "chess boxing", "description": "hybrid sport"},
    {"id": "Q2", "label": "Chess club", "description": "see https://example.com"},
    {"id": "Q3", "label": "https://spam", "description": "x"},
    {"id": "P31", "label": "instance of", "description": "property"},
]


def wikidata(calls: list[str], delay: float = 0.0) -> httpx.AsyncClient:
    async def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.params["search"])
        await asyncio.sleep(delay)
        return httpx.Response(200, json={"search": WD})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_FR_HOB_3_seed_matches_put_the_learners_category_first() -> None:
    hits = search.seed_hits("ch", "games")
    assert hits[0].label == "Chess" and all(h.seed for h in hits)
    assert search.seed_hits("ch", "science_nature")[0].label == "Chemistry"
    # a word inside the name matches too, after the prefix matches
    assert "Ice hockey" in [h.label for h in search.seed_hits("hockey", None)]


async def test_FR_HOB_3_wikidata_fills_in_after_seeds_and_is_cached() -> None:
    calls: list[str] = []
    redis = fakeredis.FakeAsyncRedis()
    async with wikidata(calls) as http:
        hits, partial = await search.search(http, redis, "  chess   b ", "games")
        again, _ = await search.search(http, redis, "Chess B", "games")
    assert not partial and calls == ["chess b"]  # the second query came from the cache
    assert [(h.qid, h.seed) for h in hits] == [("Q718", False), ("Q1", False), ("Q2", False)]
    assert hits[2].description is None  # a description with a link is dropped
    assert [h.qid for h in again] == [h.qid for h in hits]


async def test_NFR_PERF_6_slow_wikidata_returns_the_seed_matches_marked_partial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(search, "WIKIDATA_BUDGET_S", 0.05)
    async with wikidata([], delay=1.0) as http:
        hits, partial = await search.search(http, fakeredis.FakeAsyncRedis(), "badm", "sports")
    assert partial and [h.label for h in hits] == ["Badminton"]


async def test_FR_HOB_3_short_queries_return_nothing_without_a_call() -> None:
    calls: list[str] = []
    async with wikidata(calls) as http:
        assert await search.search(http, fakeredis.FakeAsyncRedis(), " c ") == ([], False)
    assert calls == []


def test_FR_HOB_3_every_result_is_short_enough_to_add() -> None:
    hit = search._clean({"id": "Q5", "label": "word " * 30})
    assert hit is not None and len(hit.label) <= 80 and hit.label.endswith("…")


async def test_FR_HOB_3_a_slow_down_reply_pauses_the_lookups_but_not_the_seeds() -> None:
    calls: list[str] = []

    async def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.params["search"])
        return httpx.Response(429, headers={"retry-after": "35"}, text="too many requests")

    redis = fakeredis.FakeAsyncRedis()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        for q in ("badm", "badmi", "badmin"):
            hits, partial = await search.search(http, redis, q, "sports")
            assert partial and [h.label for h in hits] == ["Badminton"]
    assert calls == ["badm"]  # nobody asks again until the wait is over
    assert 0 < await redis.ttl(search.PAUSE_KEY) <= 35


def test_A_1_every_service_that_calls_wikimedia_gets_the_contact_line() -> None:
    compose = (pathlib.Path(__file__).resolve().parents[3] / "docker-compose.yml").read_text()
    for name in ("api", "worker", "worker-retrieval"):
        block = re.split(r"\n  (?=[\w-]+:\n)", compose.split(f"\n  {name}:\n", 1)[1], maxsplit=1)[0]
        assert "SYNCBUD_HTTP_USER_AGENT: ${SYNCBUD_HTTP_USER_AGENT:-}" in block, name


@pytest.mark.parametrize("code", ["maxlag", "ratelimited"])
async def test_FR_HOB_3_busy_in_the_body_pauses_too(code: str) -> None:
    calls: list[int] = []

    async def handler(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, headers={"retry-after": "35"}, json={"error": {"code": code}})

    redis = fakeredis.FakeAsyncRedis()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        for q in ("badm", "badmi"):
            assert (await search.search(http, redis, q, "sports"))[1]
    assert len(calls) == 1 and await redis.ttl(search.PAUSE_KEY) > 5


def gated(calls: list[str], reply: httpx.Response) -> tuple[httpx.AsyncClient, asyncio.Event]:
    """A Wikidata that answers only once the gate is opened, so no test depends on speed."""
    gate = asyncio.Event()

    async def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.params["search"])
        await gate.wait()
        return reply

    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), gate


async def test_NFR_PERF_6_a_late_reply_still_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(search, "WIKIDATA_BUDGET_S", 0.5)
    calls: list[str] = []
    redis = fakeredis.FakeAsyncRedis()
    http, gate = gated(calls, httpx.Response(200, json={"search": WD}))
    async with http:
        assert (await search.search(http, redis, "chess b"))[1]
        gate.set()
        await asyncio.gather(*search._late.values())
        hits, partial = await search.search(http, redis, "chess b")
    assert not partial and len(hits) == 3 and calls == ["chess b"] and not search._late

    http, gate = gated(calls, httpx.Response(429, headers={"retry-after": "35"}))
    async with http:
        assert (await search.search(http, redis, "chess c"))[1]
        gate.set()
        await asyncio.gather(*search._late.values(), return_exceptions=True)
    assert await redis.ttl(search.PAUSE_KEY) > 5


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(429, headers=[(b"retry-after", b"\xb2")]),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"search": None}),
    ],
)
async def test_FR_HOB_3_odd_replies_end_as_partial(reply: httpx.Response) -> None:
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: reply)) as http:
        hits, partial = await search.search(http, fakeredis.FakeAsyncRedis(), "badm", "sports")
    assert partial and [h.label for h in hits] == ["Badminton"]


def test_FR_HOB_3_a_row_without_any_label_is_dropped() -> None:
    assert search._clean({"id": "Q5", "display": None}) is None


async def test_FR_HOB_3_lookups_are_shared_capped_and_stopped() -> None:
    calls: list[str] = []
    redis = fakeredis.FakeAsyncRedis()
    http, _ = gated(calls, httpx.Response(200, json={"search": []}))
    async with http:
        same = {id(search._shared_lookup(http, redis, q)) for q in ("zzz", "ZZZ", "zzz")}
        assert len(same) == 1  # one call for everyone who asks the same
        for i in range(search.MAX_LOOKUPS - 1):
            search._shared_lookup(http, redis, f"zzz {i}")
        assert len(search._late) == search.MAX_LOOKUPS
        assert await search.search(http, redis, "zzz new") == ([], True)  # the cap: no new call
        await redis.set(search._cache_key("zzz known"), "[]")
        assert await search.search(http, redis, "zzz known") == ([], False)  # not held up
        await search.stop_lookups()
    assert not search._late and "zzz new" not in calls
