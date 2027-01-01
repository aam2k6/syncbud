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
_URL = re.compile(r"://")
_SPACE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class Hit:
    qid: str
    label: str
    description: str | None
    seed: bool


_late: set[asyncio.Task[list[Hit]]] = set()  # look-ups past the budget, kept until they end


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


def _clean(x: dict[str, Any]) -> Hit | None:
    qid = str(x.get("id", ""))
    label = str(x.get("label") or x.get("display", {}).get("label", {}).get("value") or "")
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


async def wikidata_hits(http: httpx.AsyncClient, redis: Any, q: str) -> list[Hit]:
    key = f"syncbud:hobby-search:v2:{q.casefold()}"
    cached = await redis.get(key)
    if cached is not None:
        return [Hit(**h) for h in json.loads(cached)]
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
            await _pause(redis)
        raise
    found = r.json()
    rows = found.get("search") if isinstance(found, dict) else None
    if not isinstance(rows, list):
        raise WikipediaAPIError("unexpected-shape")
    hits = [h for x in rows if isinstance(x, dict) and (h := _clean(x))]
    await redis.set(key, json.dumps([asdict(h) for h in hits]), ex=CACHE_TTL_S)
    return hits


def _finished(task: asyncio.Task[list[Hit]]) -> None:
    _late.discard(task)
    if not task.cancelled():
        task.exception()  # read, so that a late failure is not reported as unhandled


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
        # a late reply still counts: it fills the cache for the next try, or sets the pause
        task = asyncio.create_task(wikidata_hits(http, redis, q))
        _late.add(task)
        task.add_done_callback(_finished)
        more = await asyncio.wait_for(asyncio.shield(task), WIKIDATA_BUDGET_S)
    except (TimeoutError, httpx.HTTPError, WikipediaAPIError) as exc:
        log.info("hobby_search.partial", error=type(exc).__name__)
        return hits, True
    seen = {h.qid for h in hits}
    return hits + [h for h in more if h.qid not in seen][: LIMIT - len(hits)], False
