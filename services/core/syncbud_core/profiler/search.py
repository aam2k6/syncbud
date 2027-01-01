"""FR-HOB-3 / NFR-PERF-6: hobby typeahead over the seeds, then Wikidata.

Seeds are matched in memory (the learner's category first). Wikidata's `wbsearchentities`
gives label and short description in one call; its hits are cached in Redis for a day and
the call is capped at WIKIDATA_BUDGET_S, so a slow Wikidata answer returns the seed matches
marked `partial` instead of missing the 1.2 s target. Labels and descriptions that would fail
the no-URL rule (FR-UI-6) are dropped: Wikidata text is outside data.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import asdict, dataclass
from typing import Any

import httpx
import structlog

from ..retrieval.wikipedia import BUSY_CODES, WikipediaAPIError, get
from . import seeds
from .linking import WIKIDATA_API, _params

log = structlog.get_logger()

LIMIT = 8
MAX_LABEL = 80  # HobbyCreate.label: every result must be addable
MAX_QUERY = 80
MIN_QUERY = 2
WIKIDATA_BUDGET_S = 1.0
CACHE_TTL_S = 86_400
PAUSE_KEY = "syncbud:hobby-search:pause"  # set while Wikidata asks everyone to slow down
PAUSE_MAX_S = 60
PAUSE_S = 5  # when no number of seconds is given
MAX_LOOKUPS = 20  # at once; above it, the built-in matches are the answer
LOOKUP_TIMEOUT_S = 10.0  # the http client's own timeouts are per phase
_URL = re.compile(r"://")
_SPACE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class Hit:
    qid: str
    label: str
    description: str | None
    seed: bool


# Look-ups under way, by query: shared by everyone who asks the same, kept past the budget
_late: dict[str, asyncio.Task[list[Hit]]] = {}


def normalise(q: str) -> str:
    return _SPACE.sub(" ", q).strip()[:MAX_QUERY]


def seed_hits(q: str, category: str | None, limit: int = LIMIT) -> list[Hit]:
    """Word-prefix matches on chip label or article title; the learner's category first,
    then matches at the start of the label before matches inside it."""
    needle = q.casefold()
    scored: list[tuple[int, int, int, Hit]] = []
    for ci, (cat, c) in enumerate(seeds.load().items()):
        for i, h in enumerate(c["hobbies"]):
            names = [h["label"].casefold(), h["title"].casefold(), h.get("display", "").casefold()]
            if any(n.startswith(needle) for n in names):
                where = 0
            elif any(f" {needle}" in f" {n}" for n in names):
                where = 1
            else:
                continue
            hit = Hit(h["qid"], seeds.Seed(**h).name, h["description"] or None, True)
            scored.append((0 if cat == category else 1, where, ci * 100 + i, hit))
    out: list[Hit] = []
    for *_, hit in sorted(scored, key=lambda s: s[:3]):
        if hit.qid not in {h.qid for h in out}:
            out.append(hit)
    return out[:limit]


def _display_label(x: dict[str, Any]) -> str:
    value: Any = x
    for key in ("display", "label", "value"):
        value = value.get(key) if isinstance(value, dict) else None
    return str(value or "")


def _clean(x: dict[str, Any]) -> Hit | None:
    qid = str(x.get("id", ""))
    label = str(x.get("label") or _display_label(x))
    desc = str(x.get("description") or "") or None
    if not re.fullmatch(r"Q[1-9][0-9]*", qid) or not label or _URL.search(label):
        return None
    if desc and _URL.search(desc):
        desc = None
    label = seeds.chip(label)
    if len(label) > MAX_LABEL:
        label = label[: MAX_LABEL - 1].rstrip() + "…"
    return Hit(qid, label, desc[:280] if desc else None, False)


async def _pause(redis: Any, retry_after: str = "") -> None:
    wait = int(retry_after) if re.fullmatch(r"[0-9]{1,6}", retry_after) else PAUSE_S
    await redis.set(PAUSE_KEY, "1", ex=min(max(wait, 1), PAUSE_MAX_S))


def _cache_key(q: str) -> str:
    return f"syncbud:hobby-search:v2:{q.casefold()}"


async def wikidata_hits(http: httpx.AsyncClient, redis: Any, q: str) -> list[Hit]:
    if await redis.get(PAUSE_KEY) is not None:
        raise WikipediaAPIError("paused")
    params = _params(
        action="wbsearchentities",
        search=q,
        language="en",
        uselang="en",
        type="item",
        limit=str(LIMIT),
    )
    try:
        # one try: a retry would wait longer than the budget
        r = await get(http, params, WIKIDATA_API, attempts=1)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (429, 503):
            await _pause(redis, exc.response.headers.get("retry-after", ""))
        raise
    except WikipediaAPIError as exc:  # "busy" in the body of a 200 reply
        if str(exc) in BUSY_CODES:
            await _pause(redis, exc.retry_after)
        raise
    found = r.json()
    rows = found.get("search") if isinstance(found, dict) else None
    if not isinstance(rows, list):
        raise WikipediaAPIError("unexpected-shape")
    hits = [h for x in rows if isinstance(x, dict) and (h := _clean(x))]
    await redis.set(_cache_key(q), json.dumps([asdict(h) for h in hits]), ex=CACHE_TTL_S)
    return hits


async def _lookup(http: httpx.AsyncClient, redis: Any, q: str) -> list[Hit]:
    async with asyncio.timeout(LOOKUP_TIMEOUT_S):
        return await wikidata_hits(http, redis, q)


def _shared_lookup(http: httpx.AsyncClient, redis: Any, q: str) -> asyncio.Task[list[Hit]]:
    key = q.casefold()
    if (running := _late.get(key)) is not None:
        return running
    if len(_late) >= MAX_LOOKUPS:
        raise WikipediaAPIError("too-many-lookups")

    def finished(task: asyncio.Task[list[Hit]]) -> None:
        _late.pop(key, None)
        # read, so that a late failure is not reported as unhandled
        if not task.cancelled() and (exc := task.exception()) is not None:
            log.info("hobby_search.lookup_failed", error=type(exc).__name__)

    task = _late[key] = asyncio.create_task(_lookup(http, redis, q))
    task.add_done_callback(finished)
    return task


async def _cached_or_lookup(http: httpx.AsyncClient, redis: Any, q: str) -> list[Hit]:
    cached = await redis.get(_cache_key(q))  # first: a known answer never waits for the cap
    if cached is not None:
        return [Hit(**h) for h in json.loads(cached)]
    # a late reply still counts: it fills the cache for the next try, or sets the pause
    return await asyncio.shield(_shared_lookup(http, redis, q))


async def stop_lookups() -> None:
    """Before the http and redis clients close."""
    tasks = list(_late.values())
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def search(
    http: httpx.AsyncClient, redis: Any, q: str, category: str | None = None
) -> tuple[list[Hit], bool]:
    """(hits, partial). Seeds first; Wikidata fills the rest unless it is slow or down."""
    q = normalise(q)
    if len(q) < MIN_QUERY:
        return [], False
    hits = seed_hits(q, category)
    if len(hits) >= LIMIT:
        return hits, False
    try:
        more = await asyncio.wait_for(_cached_or_lookup(http, redis, q), WIKIDATA_BUDGET_S)
    except (TimeoutError, httpx.HTTPError, WikipediaAPIError) as exc:
        log.info("hobby_search.partial", error=type(exc).__name__)
        return hits, True
    seen = {h.qid for h in hits}
    return hits + [h for h in more if h.qid not in seen][: LIMIT - len(hits)], False
