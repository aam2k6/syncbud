"""FR-INT-1: link the text of a hobby to a Wikidata item.

Candidates (spike A, docs/plans/M2.md): plain Wikidata search misses short common names ("Go",
"knitting", "Taylor Swift"), so the candidates are the union of a Wikipedia search hinted with
the picker's category word (each article mapped to its Wikidata item) and Wikidata's own entity
search; interleaved, deduplicated, top 5, labels and descriptions from Wikidata. The model then
picks one, or none. No candidates, or none picked: a free-text L1 node with low confidence.
API errors propagate (the profiler job retries); they never turn a hobby into free text.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx
import structlog
from syncbud_schemas._schema_files import load_schema
from syncbud_schemas.profiler.HobbyLinkPick import HobbyLinkPick

from .. import prompts
from ..retrieval.wikipedia import get

log = structlog.get_logger()

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
MAX_CANDIDATES = 5
# The word added to the Wikipedia search per onboarding category (spike A: "Go board game").
CATEGORY_HINT = {
    "tv_film": "TV series film",
    "anime_manga": "anime manga",
    "sports": "sport",
    "music": "music",
    "games": "game",
    "books_stories": "novel book",
    "cooking_food": "food",
    "fitness_outdoors": "sport exercise",
    "art_craft": "craft",
    "tech_making": "technology",
    "science_nature": "science",
    "something_else": "",
}
_QID = "Q"


@dataclass(frozen=True, slots=True)
class Candidate:
    qid: str
    label: str
    description: str


@dataclass(frozen=True, slots=True)
class Link:
    text: str
    qid: str | None  # None: a free-text node (FR-INT-1)
    label: str
    description: str
    confidence: str  # "linked" or "low"
    reason: str = ""
    candidates: list[Candidate] = field(default_factory=list)


def _params(**kw: str) -> dict[str, str]:
    return {**kw, "format": "json", "formatversion": "2"}


async def wikipedia_items(http: httpx.AsyncClient, query: str) -> list[str]:
    """Wikidata items of the top Wikipedia search hits, in hit order."""
    r = await get(
        http,
        _params(action="query", list="search", srsearch=query[:300], srlimit="5", srprop=""),
        WIKIPEDIA_API,
    )
    titles = [str(h["title"]) for h in r.json().get("query", {}).get("search", [])]
    if not titles:
        return []
    pp = await get(
        http,
        _params(
            action="query",
            prop="pageprops",
            ppprop="wikibase_item",
            titles="|".join(titles),
            redirects="1",
        ),
        WIKIPEDIA_API,
    )
    q = pp.json().get("query", {})
    # map each searched title (through redirects and normalisation) to its page's item
    alias: dict[str, str] = {}
    for key in ("normalized", "redirects"):
        for x in q.get(key, []):
            alias[str(x["from"])] = str(x["to"])
    item = {
        str(p["title"]): str(p.get("pageprops", {}).get("wikibase_item", ""))
        for p in q.get("pages", [])
    }
    out = []
    for t in titles:
        while t in alias and alias[t] != t:
            t = alias[t]
        qid = item.get(t, "")
        if qid.startswith(_QID):
            out.append(qid)
    return out


async def wikidata_search(http: httpx.AsyncClient, text: str) -> list[str]:
    r = await get(
        http,
        _params(
            action="wbsearchentities",
            search=text[:250],
            language="en",
            type="item",
            limit=str(MAX_CANDIDATES),
        ),
        WIKIDATA_API,
    )
    return [
        str(x["id"]) for x in r.json().get("search", []) if str(x.get("id", "")).startswith(_QID)
    ]


async def describe(http: httpx.AsyncClient, qids: Sequence[str]) -> dict[str, tuple[str, str]]:
    """English label and description per item. Wikidata keeps many proper names only under
    the multilingual `mul` label, so that is the fallback; items with neither are dropped."""
    if not qids:
        return {}
    r = await get(
        http,
        _params(
            action="wbgetentities",
            ids="|".join(qids),
            props="labels|descriptions",
            languages="en|mul",
        ),
        WIKIDATA_API,
    )
    out = {}
    for qid, e in r.json().get("entities", {}).items():
        labels = e.get("labels", {})
        label = (labels.get("en") or labels.get("mul") or {}).get("value", "")
        if label:
            out[qid] = (str(label), str(e.get("descriptions", {}).get("en", {}).get("value", "")))
    return out


def merge(hinted: Sequence[str], plain: Sequence[str], limit: int = MAX_CANDIDATES) -> list[str]:
    """Interleave the two lists (hinted first), drop repeats, keep the first `limit`."""
    out: list[str] = []
    for i in range(max(len(hinted), len(plain))):
        for src in (hinted, plain):
            if i < len(src) and src[i] not in out:
                out.append(src[i])
    return out[:limit]


async def candidates(http: httpx.AsyncClient, text: str, category: str) -> list[Candidate]:
    hint = CATEGORY_HINT.get(category, "")
    hinted = await wikipedia_items(http, f"{text} {hint}".strip())
    plain = await wikidata_search(http, text)
    qids = merge(hinted, plain)
    info = await describe(http, qids)
    return [Candidate(q, *info[q]) for q in qids if q in info]


async def pick(
    router: Any, text: str, category: str, cands: Sequence[Candidate]
) -> tuple[int, str]:
    msgs = prompts.render(
        "hobby_link",
        category=category,
        data={
            "hobby": text,
            "candidates": json.dumps(
                {
                    str(i): {"label": c.label, "description": c.description}
                    for i, c in enumerate(cands, 1)
                },
                ensure_ascii=False,
                indent=1,
            ),
        },
    )
    res = await router.structured(
        HobbyLinkPick,
        "profiler/HobbyLinkPick.json",
        load_schema("profiler/HobbyLinkPick.json"),
        msgs,
        temperature=0.0,
        max_tokens=256,
    )
    choice = int(res.value.choice)
    return (choice if 0 <= choice <= len(cands) else 0), res.value.reason


async def link(http: httpx.AsyncClient, router: Any, text: str, category: str) -> Link:
    text = " ".join(text.split())[:80]
    cands = await candidates(http, text, category)
    if not cands:
        log.info("profiler.link_free_text", reason="no candidates")
        return Link(text, None, text, "", "low", "no encyclopedia item found")
    choice, reason = await pick(router, text, category, cands)
    if choice == 0:
        return Link(text, None, text, "", "low", reason, list(cands))
    c = cands[choice - 1]
    return Link(text, c.qid, c.label, c.description, "linked", reason, list(cands))
