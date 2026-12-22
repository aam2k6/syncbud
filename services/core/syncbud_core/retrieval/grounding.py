"""Ground an aim (FR-AIM-1): read uploads and Wikipedia, chunk, embed, store, then return the
best passages with citations. Runs in the retrieval worker role (D-010)."""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

import httpx
import structlog

from ..compiler.pipeline import Grounding, SourceRef
from ..store import LearningStore
from . import wikipedia
from .chunking import chunk_document
from .documents import Document, UploadError, parse_upload
from .embed import Embedder, Reranker, cosine
from .search import Passage, StoredChunk, hybrid_search

log = structlog.get_logger()

WIKI_PAGES = 1  # D-025: a second page was off-topic for most golden aims and steered drafts
SEARCH_HITS = 3
MAX_CHUNKS_PER_DOC = 60
PASSAGES = 8


def _title_words(s: str) -> list[str]:
    """Lower-case words without a parenthetical qualifier, crudely singular."""
    s = re.sub(r"\s*\([^)]*\)", "", s.lower())
    return [
        w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")) else w
        for w in re.findall(r"[a-z0-9]+", s)
    ]


def _topic_phrase_len(query: str, title: str) -> int:
    """Length of the title when the title (qualifier dropped) is a phrase of the query: the page
    about the aim's own topic ("Vaccine" for "vaccines train the immune system"), else 0."""
    q, t = _title_words(query), _title_words(title)
    n = len(t)
    return n if n and any(q[i : i + n] == t for i in range(len(q) - n + 1)) else 0


async def pick_pages(
    embedder: Embedder, query: str, titles: Sequence[str], n: int = WIKI_PAGES
) -> list[str]:
    """The search hits about the aim's main topic (D-025, D-027).

    1. A hit whose title is itself a phrase of the query is the main-topic page; the longest
       such phrase wins ("Binary search" over "Search"). Title similarity alone picked
       "Trained immunity" for "vaccines train the immune system", on the word "train".
    2. Otherwise, and among equally long topic phrases, the titles closest to the query by
       embedding. Wikipedia's own ranking put "Python syntax and semantics" above
       "Recursion (computer science)" for recursion. Disambiguation pages never count."""
    hits = [t for t in titles if "(disambiguation)" not in t.lower()]
    if len(hits) <= 1:
        return hits[:n]
    vecs = await embedder.embed([query, *hits])
    scores = [cosine(vecs[0], v) for v in vecs[1:]]
    topic = [_topic_phrase_len(query, t) for t in hits]
    order = sorted(range(len(hits)), key=lambda i: (-topic[i], -scores[i]))  # stable on ties
    return [hits[i] for i in order[:n]]


async def _index(
    store: LearningStore,
    embedder: Embedder,
    aim_id: uuid.UUID,
    doc: Document,
    kind: str,
    refs: dict[str, SourceRef],
) -> None:
    doc_id = await store.add_document(aim_id, kind, doc.title, doc.url, doc.headings)
    refs[str(doc_id)] = SourceRef(kind, doc.title, doc.url)
    chunks = chunk_document(doc)[:MAX_CHUNKS_PER_DOC]
    if not chunks:
        return
    vectors = await embedder.embed([f"{c.heading}\n{c.text}" for c in chunks])
    await store.add(
        aim_id, [StoredChunk(c, str(doc_id), doc.title, doc.url) for c in chunks], vectors
    )


async def ground(
    store: LearningStore,
    embedder: Embedder,
    reranker: Reranker | None,
    aim_id: uuid.UUID,
    user_id: uuid.UUID,
    aim: str,
    upload_ids: Sequence[str],
    http: httpx.AsyncClient | None,
) -> Grounding:
    refs: dict[str, SourceRef] = {}
    headings: list[str] = []
    topics: list[str] = []
    for up in await store.get_uploads(user_id, upload_ids):
        try:
            doc = parse_upload(up.filename, up.content)
        except UploadError as exc:
            log.warning("ground.upload_unreadable", upload=str(up.id), error=str(exc))
            continue
        headings.extend(doc.headings)
        topics.extend(doc.headings)
        await _index(store, embedder, aim_id, doc, "upload", refs)
    if http is not None:
        try:
            query = wikipedia.search_query(aim)
            titles = await wikipedia.search(http, query, limit=SEARCH_HITS)
            for doc in await wikipedia.extracts(http, await pick_pages(embedder, query, titles)):
                topics.extend(doc.headings)
                await _index(store, embedder, aim_id, doc, "wikipedia", refs)
        except (httpx.HTTPError, ValueError, KeyError) as exc:  # degrade: uploads only
            log.warning("ground.wikipedia_failed", error=type(exc).__name__)
    passages = await hybrid_search(store, embedder, reranker, aim_id, aim, k=PASSAGES)
    return Grounding(passages, headings, refs, topics)


def to_wire(g: Grounding) -> dict[str, Any]:
    return {
        "passages": [asdict(p) for p in g.passages],
        "headings": g.headings,
        "topics": g.topics,
        "sources": {
            k: {"kind": v.kind, "title": v.title, "url": v.url} for k, v in g.sources.items()
        },
    }


def from_wire(d: dict[str, Any]) -> Grounding:
    return Grounding(
        [Passage(**p) for p in d["passages"]],
        list(d["headings"]),
        {k: SourceRef(v["kind"], v["title"], v["url"]) for k, v in d["sources"].items()},
        list(d.get("topics", [])),  # absent in jobs queued before D-023
    )
