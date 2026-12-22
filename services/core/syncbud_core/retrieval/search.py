"""Hybrid search: vector (cosine) + full text, fused with RRF, then reranked (FR-AIM-1).

`ChunkStore` has an in-memory implementation (unit tests, eval-smoke) and a Postgres one
(pgvector HNSW + tsvector GIN; syncbud_core.store). Scores are rounded and ties broken by
chunk id so the same inputs always give the same order.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from .chunking import Chunk
from .embed import Embedder, Reranker, cosine
from .fusion import rrf


@dataclass(frozen=True, slots=True)
class StoredChunk:
    chunk: Chunk
    source_id: str  # documents.id
    source_title: str
    source_url: str | None


@dataclass(frozen=True, slots=True)
class Passage:
    chunk_id: str
    source_id: str
    source_title: str
    source_url: str | None
    heading: str
    text: str
    score: float


class ChunkStore(Protocol):
    async def add(
        self, scope: uuid.UUID, items: Sequence[StoredChunk], vectors: Sequence[Sequence[float]]
    ) -> None: ...
    async def by_vector(
        self, scope: uuid.UUID, vector: Sequence[float], k: int
    ) -> list[StoredChunk]: ...
    async def by_text(self, scope: uuid.UUID, query: str, k: int) -> list[StoredChunk]: ...


_WORD = re.compile(r"[a-z0-9]+")


@dataclass
class InMemoryChunkStore:
    rows: dict[uuid.UUID, list[tuple[StoredChunk, list[float]]]] = field(default_factory=dict)

    async def add(
        self, scope: uuid.UUID, items: Sequence[StoredChunk], vectors: Sequence[Sequence[float]]
    ) -> None:
        bucket = self.rows.setdefault(scope, [])
        known = {sc.chunk.id for sc, _ in bucket}
        for item, vec in zip(items, vectors, strict=True):
            if item.chunk.id not in known:
                bucket.append((item, list(vec)))

    async def by_vector(
        self, scope: uuid.UUID, vector: Sequence[float], k: int
    ) -> list[StoredChunk]:
        scored = [
            (round(cosine(vector, v), 6), sc.chunk.id, sc) for sc, v in self.rows.get(scope, [])
        ]
        return [sc for _, _, sc in sorted(scored, key=lambda x: (-x[0], x[1]))[:k]]

    async def by_text(self, scope: uuid.UUID, query: str, k: int) -> list[StoredChunk]:
        q = set(_WORD.findall(query.lower()))
        scored = []
        for sc, _ in self.rows.get(scope, []):
            words = _WORD.findall(sc.chunk.text.lower())
            hits = sum(1 for w in words if w in q)
            if hits:
                scored.append((round(hits / (len(words) ** 0.5), 6), sc.chunk.id, sc))
        return [sc for _, _, sc in sorted(scored, key=lambda x: (-x[0], x[1]))[:k]]


async def hybrid_search(
    store: ChunkStore,
    embedder: Embedder,
    reranker: Reranker | None,
    scope: uuid.UUID,
    query: str,
    *,
    k: int = 8,
    candidates: int = 20,
) -> list[Passage]:
    (qvec,) = await embedder.embed([query])
    by_vec = await store.by_vector(scope, qvec, candidates)
    by_txt = await store.by_text(scope, query, candidates)
    pool = {sc.chunk.id: sc for sc in [*by_vec, *by_txt]}
    fused = rrf([[sc.chunk.id for sc in by_vec], [sc.chunk.id for sc in by_txt]])[:candidates]
    ids = [cid for cid, _ in fused]
    if reranker is not None and ids:
        scores = await reranker.rerank(query, [pool[c].chunk.text for c in ids])
        ranked = sorted(zip(ids, scores, strict=True), key=lambda x: (-x[1], x[0]))
    else:
        ranked = fused
    out = []
    for cid, score in ranked[:k]:
        sc = pool[cid]
        out.append(
            Passage(
                cid,
                sc.source_id,
                sc.source_title,
                sc.source_url,
                sc.chunk.heading,
                sc.chunk.text,
                round(score, 6),
            )
        )
    return out
