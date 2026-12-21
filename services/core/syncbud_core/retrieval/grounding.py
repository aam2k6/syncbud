"""Ground an aim (FR-AIM-1): read uploads and Wikipedia, chunk, embed, store, then return the
best passages with citations. Runs in the retrieval worker role (D-010)."""

from __future__ import annotations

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
from .embed import Embedder, Reranker
from .search import Passage, StoredChunk, hybrid_search

log = structlog.get_logger()

WIKI_PAGES = 2
MAX_CHUNKS_PER_DOC = 60
PASSAGES = 8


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
            titles = await wikipedia.search(http, wikipedia.search_query(aim), limit=3)
            for doc in await wikipedia.extracts(http, titles[:WIKI_PAGES]):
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
