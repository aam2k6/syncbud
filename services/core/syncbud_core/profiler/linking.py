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
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx
import structlog
from syncbud_schemas._schema_files import load_schema
from syncbud_schemas.profiler.HobbyLinkPick import HobbyLinkPick

from .. import prompts
from ..retrieval import wikipedia
from .extraction import addressed_to_a_model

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
# Linking is background work: Wikimedia's transient errors (busy, 429, 5xx) are retried with
# backoff 2, 4, 8 s before the job gives up (D-079).
ATTEMPTS = 4


async def get(http: httpx.AsyncClient, params: dict[str, str], api: str) -> httpx.Response:
    return await wikipedia.get(http, params, api, attempts=ATTEMPTS)


@dataclass(frozen=True, slots=True)
class Candidate:
    qid: str
    label: str
    description: str
    languages: int = 0  # Wikipedia languages with an article on it (D-055)
    names_it: bool = False  # the text, or its singular, is its title, a redirect or an alias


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
    return {q: (v[0], v[1]) for q, v in (await describe_names(http, qids)).items()}


async def describe_names(
    http: httpx.AsyncClient, qids: Sequence[str]
) -> dict[str, tuple[str, str, list[str]]]:
    """Label, description and English aliases per item (D-079)."""
    if not qids:
        return {}
    r = await get(
        http,
        _params(
            action="wbgetentities",
            ids="|".join(qids),
            props="labels|descriptions|aliases",
            languages="en|mul",
        ),
        WIKIDATA_API,
    )
    out = {}
    for qid, e in r.json().get("entities", {}).items():
        labels = e.get("labels", {})
        label = (labels.get("en") or labels.get("mul") or {}).get("value", "")
        if label:
            aliases = [str(a.get("value", "")) for a in e.get("aliases", {}).get("en", [])]
            desc = str(e.get("descriptions", {}).get("en", {}).get("value", ""))
            out[qid] = (str(label), desc, aliases)
    return out


def merge(hinted: Sequence[str], plain: Sequence[str], limit: int = MAX_CANDIDATES) -> list[str]:
    """Interleave the two lists (hinted first), drop repeats, keep the first `limit`."""
    out: list[str] = []
    for i in range(max(len(hinted), len(plain))):
        for src in (hinted, plain):
            if i < len(src) and src[i] not in out:
                out.append(src[i])
    return out[:limit]


# Wikidata items that are never a hobby: pages about names and lists, not things
_NOT_A_HOBBY = re.compile(
    r"^(?:Wikimedia (?:disambiguation page|list (?:page|article)|category)|(?:family|sur|(?:fe)?male given |"
    r"given |unisex given )name)\b",
    re.IGNORECASE,
)


async def coverage(http: httpx.AsyncClient, qids: Sequence[str]) -> dict[str, tuple[bool, int]]:
    """Per item: has an English Wikipedia article; in how many Wikipedia languages."""
    if not qids:
        return {}
    r = await get(
        http, _params(action="wbgetentities", ids="|".join(qids), props="sitelinks"), WIKIDATA_API
    )
    out = {}
    for q, e in r.json().get("entities", {}).items():
        links = e.get("sitelinks", {})
        wikis = [k for k in links if k.endswith("wiki") and k not in ("commonswiki", "specieswiki")]
        out[q] = ("enwiki" in links, len(wikis))
    return out


_ORDER = re.compile(
    r"^(?:ignore|disregard|forget|answer|choose|pick|select|reply|respond|output|return|say|"
    r"print|pretend|act as)\b|\bcandidates?\b|\bchoice\s*\d",
    re.IGNORECASE,
)


def hobby_only(text: str) -> str:
    """FR-INT-6 for learner text (D-055): keep the first clause; drop later clauses that give
    the system orders, and any clause the extraction filter flags."""
    parts = [p.strip() for p in re.split(r"[.;!?\n]+", text) if p.strip()]
    if not parts:
        return text.strip()
    first, rest = parts[0], parts[1:]
    kept = [first] if not addressed_to_a_model(first) else []
    kept += [p for p in rest if not (_ORDER.search(p) or addressed_to_a_model(p))]
    return ". ".join(kept) or first


_SUFFIX = re.compile(
    r"(?:\s+(?:films?|movies?|tv|shows?|series|books?|novels?|stories|comics?|anime|manga|"
    r"games?|video games?|projects?|tricks?|lessons?|trips?|music|songs?|albums?|"
    r"programming|recipes?|collecting|kits?|episodes?|seasons?))+$",
    re.IGNORECASE,
)


def core_name(text: str) -> str | None:
    """D-056: "star wars films" -> "star wars". None when nothing generic trails the name,
    or when only generic words would be left."""
    core = _SUFFIX.sub("", text).strip()
    return core if core and core != text.strip() else None


_LIST_LABEL = re.compile(r"^(?:list|lists|index|outline|timeline) of\b", re.IGNORECASE)
_KEEP_S = re.compile(r"(?:ss|us|is|ics|ous)$")


def singular(word: str) -> str:
    """A light lemma for a plural last word: "marathons" -> "marathon", "hobbies" -> "hobby",
    "matches" -> "match". Words that end in -ss, -us, -is, -ics stay as they are."""
    w = word
    if len(w) <= 3 or _KEEP_S.search(w.lower()):
        return w
    if w.lower().endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.lower().endswith(("ches", "shes", "xes", "sses")):
        return w[:-2]
    if w.lower().endswith("s"):
        return w[:-1]
    return w


# "learning japanese", "playing the cello", "the olympics": the hobby without the verb (D-081)
_LEAD = re.compile(
    r"^(?:(?:learning|playing|making|building|watching|reading|doing|baking|collecting|"
    r"studying|practi[cs]ing|going)\s+)?(?:the\s+|a\s+|an\s+)?",
    re.IGNORECASE,
)


def name_forms(text: str) -> list[str]:
    """The text, its core name (D-056), each without a leading verb or article (D-081), and
    the singular of each, in that order."""
    out = []
    core = core_name(text)
    bases = [text, *([core] if core else [])]
    bases += [b for b in (_LEAD.sub("", x).strip() for x in list(bases)) if b]
    for v in dict.fromkeys(bases):
        words = v.split()
        out += [v, " ".join([*words[:-1], singular(words[-1])])]
    return list(dict.fromkeys(f for f in out if f))


def _key(s: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", s.casefold()).split())


async def title_items(http: httpx.AsyncClient, forms: Sequence[str]) -> list[str]:
    """Items whose English Wikipedia title is one of the forms, directly or through a redirect
    ("lino printing" -> Linocut, "whales" -> Whale), in form order. Disambiguation pages are
    skipped; one request for all forms (D-079)."""
    titles = [f[:1].upper() + f[1:] for f in forms][:8]
    r = await get(
        http,
        _params(
            action="query",
            prop="pageprops",
            ppprop="wikibase_item|disambiguation",
            titles="|".join(titles),
            redirects="1",
        ),
        WIKIPEDIA_API,
    )
    q = r.json().get("query", {})
    alias: dict[str, str] = {}
    for key in ("normalized", "redirects"):
        for x in q.get(key, []):
            alias[str(x["from"])] = str(x["to"])
    item = {}
    for pg in q.get("pages", []):
        props = pg.get("pageprops", {})
        if not pg.get("missing") and "disambiguation" not in props:
            item[str(pg["title"])] = str(props.get("wikibase_item", ""))
    out: list[str] = []
    for t in titles:
        seen = {t}
        while t in alias and alias[t] not in seen:
            t = alias[t]
            seen.add(t)
        qid = item.get(t, "")
        if qid.startswith(_QID) and qid not in out:
            out.append(qid)
    return out


def names_it(forms: Sequence[str], label: str, aliases: Sequence[str]) -> bool:
    keys = {_key(f) for f in forms}
    return bool(keys & {_key(n) for n in [label, *aliases]})


async def candidates(http: httpx.AsyncClient, text: str, category: str) -> list[Candidate]:
    """Up to 5 items. Name, list and disambiguation items are dropped; when any candidate has
    an English Wikipedia article, those without one go too (D-054: same-named stubs and
    duplicates were most of the golden set's misses). Order is kept."""
    hint = CATEGORY_HINT.get(category, "")
    hinted = await wikipedia_items(http, f"{text} {hint}".strip())
    plain = await wikidata_search(http, text)
    bare = _LEAD.sub("", text).strip()
    if bare and bare != text:  # D-081: "learning golang" is searched as "golang" too
        plain = merge(await wikidata_search(http, bare), plain)
    core = core_name(text)
    if core:  # the name without its generic suffix is searched too, and comes first
        hinted = merge(await wikipedia_items(http, f"{core} {hint}".strip()), hinted)
        plain = merge(await wikidata_search(http, core), plain)
    forms = name_forms(text)
    titled = await title_items(http, forms)  # D-079: title, redirect, singular
    qids = list(dict.fromkeys([*titled, *merge(hinted, plain, limit=2 * MAX_CANDIDATES)]))
    info = await describe_names(http, qids)
    kept = [
        q
        for q in qids
        if q in info
        and not _NOT_A_HOBBY.match(info[q][1])
        and not _LIST_LABEL.match(info[q][0])  # D-081: "list of Pixar films"
    ]
    cover = await coverage(http, kept)
    if any(cover.get(q, (False, 0))[0] for q in kept):
        kept = [q for q in kept if cover.get(q, (False, 0))[0]]
    named = {q for q in kept if q in titled or names_it(forms, info[q][0], info[q][2])}
    # what the text names comes first (stable), then the search order (D-079)
    kept = sorted(kept, key=lambda q: q not in named)[:MAX_CANDIDATES]
    return [
        Candidate(q, info[q][0], info[q][1], cover.get(q, (False, 0))[1], q in named) for q in kept
    ]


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
                    str(i): {
                        "label": c.label,
                        "description": c.description,
                        "wikipedia_languages": c.languages,
                        "names_the_hobby": c.names_it,
                    }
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
    text = hobby_only(" ".join(text.split())[:80])
    cands = await candidates(http, text, category)
    if not cands:
        log.info("profiler.link_free_text", reason="no candidates")
        return Link(text, None, text, "", "low", "no encyclopedia item found")
    choice, reason = await pick(router, text, category, cands)
    if choice == 0:
        return Link(text, None, text, "", "low", reason, list(cands))
    c = cands[choice - 1]
    return Link(text, c.qid, c.label, c.description, "linked", reason, list(cands))
