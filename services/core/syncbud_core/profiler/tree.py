"""FR-INT-2: the Interest Graph around a hobby: L0 category, L1 hobby, L2 sub-interests, L3
specific details.

Spike B (docs/plans/M2.md): Wikidata properties alone give children for 12 of 15 hobbies;
adding the hobby's Wikipedia topic category (with maintenance, people and by-year categories
filtered out) gives 15 of 15. Children of an item: items that are part of it (P361 part of,
P179 part of the series, P8345 media franchise), found with CirrusSearch `haswbstatement`, and
the item's own "has part(s)" claims (P527); then the members of `Category:<article title>`.
L3 is the same lookup one level down, done later (FR-INT-10: deeper levels fill in after L1).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

import httpx

from ..retrieval.wikipedia import get
from .linking import WIKIDATA_API, WIKIPEDIA_API, describe

MAX_CHILDREN = 12  # FR-HOB-3: 8-12 chips
PART_OF = ("P361", "P179", "P8345")  # part of, part of the series, media franchise
HAS_PART = "P527"
# A topic category's articles are used only when it has fewer subcategories than this: in
# Category:Taylor Swift they were a spider species and a cat named after her.
MIN_SUBCATS = 4
# Category names that are not sub-interests: bookkeeping, people, places, dates, media.
_NOT_INTEREST = re.compile(
    r"\b(?:by (?:year|decade|century|country|nationality|city|region|continent|location|"
    r"populated place|type|genre|medium|period)|lists?|stubs?|templates?|images?|"
    r"navigational boxes|wikipedia|articles|redirects|portals?|people|players|personnel|"
    r"coaches|writers|artists|musicians|actors|characters|executives|administrators|"
    r"organi[sz]ations|companies|clubs in|venues|mass media|album covers|audio samples|"
    r"controversies|cultural depictions|named after|history of|in popular culture|"
    r"in fiction|works about|related|commons)\b"
    r"|\b1\d{3}\b|\b2\d{3}\b",
    re.IGNORECASE,
)


@dataclass(slots=True)
class Node:
    label: str
    depth: int  # 0 category, 1 hobby, 2 sub-interest, 3 detail
    qid: str | None = None
    title: str | None = None  # English Wikipedia article or category title
    source: str = "wikidata"  # wikidata | category | onboarding | free_text
    children: list[Node] = field(default_factory=list)


def is_interest(name: str) -> bool:
    return not _NOT_INTEREST.search(name)


def _norm(s: str) -> str:
    return re.sub(r"[\W_]+", " ", s.lower()).strip()


async def enwiki_title(http: httpx.AsyncClient, qid: str) -> str | None:
    r = await get(
        http,
        {
            "action": "wbgetentities",
            "ids": qid,
            "props": "sitelinks",
            "sitefilter": "enwiki",
            "format": "json",
            "formatversion": "2",
        },
        WIKIDATA_API,
    )
    ent = r.json().get("entities", {}).get(qid, {})
    title = ent.get("sitelinks", {}).get("enwiki", {}).get("title")
    return str(title) if title else None


async def wikidata_children(http: httpx.AsyncClient, qid: str, limit: int = 20) -> list[str]:
    """Items that are part of `qid` (by search relevance), then `qid`'s own parts."""
    query = "haswbstatement:" + "|".join(f"{p}={qid}" for p in PART_OF)
    r = await get(
        http,
        {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": str(limit),
            "srprop": "",
            "srnamespace": "0",
            "format": "json",
            "formatversion": "2",
        },
        WIKIDATA_API,
    )
    found = [str(h["title"]) for h in r.json().get("query", {}).get("search", [])]
    claims = await get(
        http,
        {
            "action": "wbgetclaims",
            "entity": qid,
            "property": HAS_PART,
            "format": "json",
            "formatversion": "2",
        },
        WIKIDATA_API,
    )
    for c in claims.json().get("claims", {}).get(HAS_PART, []):
        v = c.get("mainsnak", {}).get("datavalue", {}).get("value", {})
        if isinstance(v, dict) and str(v.get("id", "")).startswith("Q"):
            found.append(str(v["id"]))
    return [q for q in dict.fromkeys(found) if q.startswith("Q") and q != qid]


async def category_children(http: httpx.AsyncClient, title: str, limit: int = 40) -> list[str]:
    """Sub-interests from `Category:<title>`: subcategories first, then articles."""
    r = await get(
        http,
        {
            "action": "query",
            "list": "categorymembers",
            "cmtitle": f"Category:{title}",
            "cmtype": "subcat|page",
            "cmlimit": str(limit),
            "format": "json",
            "formatversion": "2",
        },
        WIKIPEDIA_API,
    )
    members = r.json().get("query", {}).get("categorymembers", [])
    subs = [str(m["title"]).removeprefix("Category:") for m in members if m.get("ns") == 14]
    subs = [t for t in subs if t != title and is_interest(t)]
    if len(subs) >= MIN_SUBCATS:  # pages in a topic category are often loose ends
        return subs
    pages = [str(m["title"]) for m in members if m.get("ns") == 0]
    return [*subs, *(t for t in pages if t != title and is_interest(t))]


async def topic_categories(http: httpx.AsyncClient, title: str, label: str) -> list[str]:
    """The article's own visible categories that name the hobby, e.g. "Sourdough breads" for
    Sourdough, "Dune (franchise) novels" for Dune (novel): used when `Category:<title>` is
    missing or empty."""
    r = await get(
        http,
        {
            "action": "query",
            "prop": "categories",
            "titles": title,
            "clshow": "!hidden",
            "cllimit": "50",
            "redirects": "1",
            "format": "json",
            "formatversion": "2",
        },
        WIKIPEDIA_API,
    )
    words = {w for w in _norm(label).split() if len(w) >= 3}
    out = []
    for page in r.json().get("query", {}).get("pages", []):
        for c in page.get("categories", []):
            name = str(c["title"]).removeprefix("Category:")
            if words & set(_norm(name).split()) and is_interest(name):
                out.append(name)
    return out


async def children(http: httpx.AsyncClient, node: Node, limit: int = MAX_CHILDREN) -> list[Node]:
    """Up to `limit` children of a hobby node, Wikidata first, deduplicated by name."""
    depth = node.depth + 1
    seen = {_norm(node.label)}
    out: list[Node] = []

    def add(n: Node) -> None:
        key = _norm(n.label)
        if key and key not in seen and len(out) < limit and is_interest(n.label):
            seen.add(key)
            out.append(n)

    if node.qid:
        kids = await wikidata_children(http, node.qid)
        info = await describe(http, kids[:50])
        for q in kids:
            if q in info:
                add(Node(info[q][0], depth, q))
    title = node.title or (await enwiki_title(http, node.qid) if node.qid else None)
    node.title = title
    if title:
        seen.add(_norm(title))  # "Dune (novel)" is not a child of Dune (novel)
    if title and len(out) < limit:
        members = await category_children(http, title)
        if not members:  # no topic category of its own: one that names the hobby
            for cat in (await topic_categories(http, title, node.label))[:2]:
                members += await category_children(http, cat)
        for t in members:
            add(Node(t, depth, None, t, "category"))
    return out


async def build(http: httpx.AsyncClient, category_label: str, label: str, qid: str | None) -> Node:
    """L0 -> L1 -> L2. A free-text hobby (no item) gets no children yet: its L2 choice is
    offered later in the drawer (FR-HOB-4)."""
    hobby = Node(label, 1, qid, source="wikidata" if qid else "free_text")
    if qid:
        hobby.children = await children(http, hobby)
    return Node(category_label, 0, source="onboarding", children=[hobby])


def depth(root: Node) -> int:
    """Levels below L0 that exist (1: hobby only, 2: with sub-interests, 3: with details)."""
    best = 0
    stack: list[tuple[Node, int]] = [(c, 1) for c in root.children]
    while stack:
        n, d = stack.pop()
        best = max(best, d)
        stack.extend((c, d + 1) for c in n.children)
    return best


def path(nodes: Sequence[Node]) -> list[str]:
    return [n.label for n in nodes]
