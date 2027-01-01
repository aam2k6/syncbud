"""FR-HOB-10: pre-warm the hobby cache for every seed, so seed picks are Ready at once.

For each seed: the L0 category and L1 item nodes, the L2 chips, and the lean L1 schema (the
seed's Wikipedia title is known, so no linking call). Fresh schemas are kept; schemas older
than 30 days are refreshed (FR-INT-4). Runs inside a time budget, one seed at a time (the
LLM worker's other slot stays free for learners); what is left carries over to the next run.
CLAUDE.md rule 6: a progress line with an ETA at least every 10 minutes (and every 10
seeds), and a loud failure when no seed has finished for 30 minutes.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any

import structlog

from . import sources
from .cache import HobbyNode, category_node_id
from .pipeline import THIN_ELEMENTS, WIKI, ProfilerDeps, _extract_l1
from .seeds import Seed, load, seeds

log = structlog.get_logger()

PROGRESS_EVERY_S = 600
PROGRESS_EVERY_N = 10
STALL_S = 1800
PAUSE_S = 1.0  # after a seed that called Wikimedia
BACKOFF_S = 60.0  # after HTTP 429 (the API's Retry-After was already honoured once)


class PrewarmStalledError(RuntimeError):
    """No seed finished for STALL_S seconds: stop and say so (rule 6)."""


async def warm(deps: ProfilerDeps, seed: Seed, category: str) -> str:
    """One seed: "kept" (fresh in cache), "checked" (an older schema still valid under the
    D-069 rules), "ready", "thin" or "refreshed"."""
    l0 = await deps.cache.put_node(HobbyNode(category_node_id(category), category, 0))
    url = WIKI + seed.title.replace(" ", "_")
    l1 = await deps.cache.put_node(
        HobbyNode(uuid.uuid4(), seed.name, 1, seed.qid, seed.description, l0.id, [url])
    )
    if not await deps.cache.children(l1.id):
        root = await deps.tree(deps.http, category, seed.label, seed.qid)
        for kid in root.children[0].children if root.children else []:
            urls = [WIKI + kid.title.replace(" ", "_")] if kid.title else []
            await deps.cache.put_node(
                HobbyNode(uuid.uuid4(), kid.label, 2, kid.qid, "", l1.id, urls)
            )
    cached = await deps.cache.schema(l1.id)
    quoted = cached is not None and sources.quoted(cached.schema)
    if (
        cached is not None
        and not cached.stale()
        and cached.fetched_at >= sources.RULES_SINCE
        and quoted
    ):
        return "kept"  # built under the current rules: no need to look the item up again
    links = await deps.links(deps.http, seed.qid)
    if cached is not None and not cached.stale() and quoted:
        kept = len(cached.schema.get("elements", []))
        if not sources.outdated(cached.fetched_at, kept, THIN_ELEMENTS, links.person):
            return "checked"  # an older schema the current rules leave as it is
    # D-084: a schema without exact source quotes is rebuilt here, within the budget, never
    # on a learner's pick (that would make a seed pick slow)
    doc = await deps.page(deps.http, seed.title)
    n = await _extract_l1(deps, l1.id, seed.label, seed.qid, links, doc)
    if cached is not None:
        return "refreshed"
    return "ready" if n >= THIN_ELEMENTS else "thin"


async def prewarm(
    deps: ProfilerDeps,
    budget_s: float,
    *,
    clock: Callable[[], float] = time.monotonic,
    report: Callable[[str], Any] = print,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Counter[str]:
    todo, seen = [], set()
    for cat in load():
        for s in seeds(cat):
            if s.qid not in seen:  # D-067: an item on two cards (Pokémon) is warmed once
                seen.add(s.qid)
                todo.append((cat, s))
    counts: Counter[str] = Counter()
    start = last_progress = last_done = clock()
    for i, (cat, seed) in enumerate(todo, 1):
        now = clock()
        if now - start > budget_s:
            counts["left_for_next_run"] = len(todo) - i + 1
            break
        if now - last_done > STALL_S:
            raise PrewarmStalledError(
                f"no seed finished for {now - last_done:.0f} s (at {i}/{len(todo)}); stopping"
            )
        try:
            got = await warm(deps, seed, cat)
            counts[got] += 1
            last_done = clock()
            if got != "kept":  # it went to Wikimedia: pace the run (their API etiquette)
                await sleep(PAUSE_S)
        except Exception as exc:  # counted per seed; a stall stops the run
            counts["error"] += 1
            resp = getattr(exc, "response", None)  # an HTTP error says which call and status
            if getattr(resp, "status_code", None) == 429:  # rate-limited: back off before the next
                await sleep(BACKOFF_S)
            log.warning(
                "prewarm.seed_failed",
                qid=seed.qid,
                error=type(exc).__name__,
                status=getattr(resp, "status_code", None),
                url=str(resp.request.url)[:200] if resp is not None else None,
            )
        now = clock()
        if now - last_done > STALL_S:
            raise PrewarmStalledError(
                f"no seed finished for {now - last_done:.0f} s (at {i}/{len(todo)}); stopping"
            )
        if i % PROGRESS_EVERY_N == 0 or now - last_progress >= PROGRESS_EVERY_S or i == len(todo):
            done = now - start
            eta = done / i * (len(todo) - i)
            report(f"prewarm: {i}/{len(todo)} seeds; {dict(counts)}; {done:.0f} s, ETA {eta:.0f} s")
            last_progress = now
    report(f"prewarm: finished {dict(counts)}")
    return counts
