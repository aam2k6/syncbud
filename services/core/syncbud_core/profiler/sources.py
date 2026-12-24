"""What a hobby schema is extracted from (Akul, D-069).

- **Thin article, parent too:** when the item's own article gives fewer than
  THIN_ARTICLE_CHARS of usable passages, passages from its parent's article (Wikidata P279
  subclass of, then P31 instance of) fill the rest of the budget. Each element still cites the
  article its passage came from. Broad classes ("television series", "human") are never used:
  their articles say nothing specific about the hobby.
- **People and groups (fandom of public work):** for an item that is a person or a group, only
  sections about their work are read (career, discography, tours, performances...), never the
  lead or personal sections, and `extraction` drops any element that mentions personal life.
  Code decides this, not the model.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx
import structlog

from ..retrieval.documents import Document
from ..retrieval.wikipedia import get
from .linking import WIKIDATA_API

log = structlog.get_logger()

THIN_ARTICLE_CHARS = 1_500
# Schemas cached before these rules were built without them: refreshed if they matter (thin
# or a person), see `outdated`.
RULES_SINCE = datetime(2026, 12, 24, 18, 40, tzinfo=UTC)  # D-069, D-083, D-084: thin, people

# human, musical group, musical ensemble, rock band, boy band, girl group, musical duo, musical
# trio (labels checked on Wikidata, 2026-12-24)
PERSON_CLASSES = frozenset(
    {"Q5", "Q215380", "Q2088357", "Q5741069", "Q216337", "Q641066", "Q9212979", "Q281643"}
)
# Classes too broad to describe a hobby: works, media formats, abstract types (labels checked).
GENERIC_CLASSES = frozenset(
    {
        "Q5",  # human
        "Q11424",  # film
        "Q5398426",  # television series
        "Q7889",  # video game
        "Q7725634",  # literary work
        "Q47461344",  # written work
        "Q482994",  # album
        "Q134556",  # single
        "Q151885",  # concept
        "Q35120",  # entity
        "Q1047113",  # field of study
        "Q11862829",  # academic discipline
        "Q349",  # sport
        "Q1792379",  # art genre
        "Q1914636",  # activity
        "Q47728",  # hobby
        "Q17537576",  # creative work
    }
)


@dataclass(frozen=True, slots=True)
class ItemLinks:
    instance_of: list[str] = field(default_factory=list)
    subclass_of: list[str] = field(default_factory=list)

    @property
    def person(self) -> bool:
        return bool(PERSON_CLASSES & set(self.instance_of))

    def parent(self) -> str | None:
        """The first specific parent: a subclass link before an instance link."""
        for q in [*self.subclass_of, *self.instance_of]:
            if q not in GENERIC_CLASSES and q not in PERSON_CLASSES:
                return q
        return None


async def item_links(http: httpx.AsyncClient, qid: str) -> ItemLinks:
    """P31 and P279 only: `wbgetclaims` per property is a small reply, where all of an item's
    claims (wbgetentities) are large and were rate-limited in pre-warm (HTTP 429)."""

    async def ids(prop: str) -> list[str]:
        r = await get(
            http,
            {"action": "wbgetclaims", "entity": qid, "property": prop, "format": "json"},
            WIKIDATA_API,
        )
        out = []
        for c in r.json().get("claims", {}).get(prop, []):
            v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
            if isinstance(v, dict) and isinstance(v.get("id"), str):
                out.append(v["id"])
        return out

    return ItemLinks(await ids("P31"), await ids("P279"))


@dataclass(frozen=True, slots=True)
class Sources:
    doc: Document | None
    extra: Document | None  # the parent's article, only for a thin article
    person: bool


# Curated parents where Wikidata's is wrong (Akul, 2026-12-24, D-077): model building's
# P279 "scientific modeling" is a science activity, not the hobby; the hobby is scale models.
PARENT_OVERRIDE = {"Q917912": "Q6498959"}  # model building -> scale model
# A parent in a scholarly domain is never mixed into a hobby that is not (D-077).
_SCHOLARLY = re.compile(
    r"\b(?:scientific|academic|scholarly|discipline|branch of (?:science|study|knowledge)|"
    r"field of (?:study|science|research)|mathematical|theory|theoretical)\b",
    re.IGNORECASE,
)


def same_domain(seed_description: str, parent_description: str) -> bool:
    """False when the parent is scholarly and the seed is not ("hobby of building physical
    models" vs "scientific activity")."""
    return not (_SCHOLARLY.search(parent_description) and not _SCHOLARLY.search(seed_description))


async def descriptions(http: httpx.AsyncClient, qids: list[str]) -> dict[str, str]:
    r = await get(
        http,
        {
            "action": "wbgetentities",
            "ids": "|".join(qids),
            "props": "descriptions",
            "languages": "en",
            "format": "json",
        },
        WIKIDATA_API,
    )
    return {
        q: str(e.get("descriptions", {}).get("en", {}).get("value", ""))
        for q, e in r.json().get("entities", {}).items()
    }


async def parent_of(http: httpx.AsyncClient, qid: str, links: ItemLinks) -> str | None:
    """The parent whose article may fill a thin one: curated first, else Wikidata's, and only
    when it stays in the seed's domain."""
    if qid in PARENT_OVERRIDE:
        return PARENT_OVERRIDE[qid]
    parent = links.parent()
    if parent is None or not qid:
        return parent
    desc = await descriptions(http, [qid, parent])
    if not same_domain(desc.get(qid, ""), desc.get(parent, "")):
        log.info("profiler.parent_other_domain", qid=qid, parent=parent)
        return None
    return parent


async def gather(
    http: httpx.AsyncClient,
    links: ItemLinks,
    doc: Document | None,
    article: Callable[[httpx.AsyncClient, str], Awaitable[Document | None]],
    own_chars: Callable[[Document], int],
    qid: str = "",
) -> Sources:
    if links.person:  # never mix in another article about a person
        return Sources(doc, None, True)
    if doc is not None and own_chars(doc) >= THIN_ARTICLE_CHARS:
        return Sources(doc, None, False)
    parent = await parent_of(http, qid, links)
    extra = await article(http, parent) if parent else None
    return Sources(doc, extra, False)


def quoted(schema: dict[str, object]) -> bool:
    """Every citation carries the exact source text (D-084)."""
    els = schema.get("elements", [])
    return isinstance(els, list) and all(
        isinstance(e, dict) and all("quote" in c for c in e.get("citations", [])) for e in els
    )


def outdated(fetched_at: datetime, elements: int, thin_below: int, person: bool) -> bool:
    """A schema cached before RULES_SINCE is rebuilt when the new rules change it."""
    return fetched_at < RULES_SINCE and (person or elements < thin_below)
