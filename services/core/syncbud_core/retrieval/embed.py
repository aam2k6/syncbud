"""Embeddings and reranking behind small protocols (D-010).

The retrieval worker role loads fastembed (bge-small-en-v1.5, 384 dims) and the MiniLM
cross-encoder. Other processes use `QueueEmbedder` (worker jobs) and never load the models.
`HashEmbedder` is a deterministic, model-free stand-in for unit tests only.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from typing import Any, Protocol

DIM = 384
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"


class Embedder(Protocol):
    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class Reranker(Protocol):
    async def rerank(self, query: str, docs: Sequence[str]) -> list[float]: ...


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return 0.0 if na == 0 or nb == 0 else dot / (na * nb)


def _round(v: Sequence[float]) -> list[float]:
    return [round(float(x), 6) for x in v]  # determinism across runs and platforms


class FastEmbedEmbedder:
    def __init__(self, cache_dir: str | None = None, threads: int = 1) -> None:
        from fastembed import TextEmbedding

        self._model: Any = TextEmbedding(EMBED_MODEL, cache_dir=cache_dir, threads=threads)

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        import asyncio

        def run() -> list[list[float]]:
            return [_round(v) for v in self._model.embed(list(texts), batch_size=4)]

        return await asyncio.to_thread(run)


class FastEmbedReranker:
    def __init__(self, cache_dir: str | None = None, threads: int = 1) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._model: Any = TextCrossEncoder(RERANK_MODEL, cache_dir=cache_dir, threads=threads)

    async def rerank(self, query: str, docs: Sequence[str]) -> list[float]:
        import asyncio

        def run() -> list[float]:
            return [round(float(s), 6) for s in self._model.rerank(query, list(docs), batch_size=4)]

        return await asyncio.to_thread(run)


_WORD = re.compile(r"[a-z0-9]+")


def _stem(w: str) -> str:
    for suf in ("ing", "es", "s", "'s"):
        if w.endswith(suf) and len(w) > len(suf) + 2:
            return w[: -len(suf)]
    return w


class HashEmbedder:
    """Bag of stemmed words and character trigrams hashed into DIM buckets. Tests only."""

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * DIM
            words = [_stem(w) for w in _WORD.findall(t.lower())]
            feats = words + [w[i : i + 3] for w in words for i in range(max(len(w) - 2, 1))]
            for f in feats:
                h = int(hashlib.md5(f.encode(), usedforsecurity=False).hexdigest(), 16)
                v[h % DIM] += 1.0 if f in words else 0.3
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append(_round([x / n for x in v]))
        return out


class OverlapReranker:
    """Word-overlap scores. Tests only."""

    async def rerank(self, query: str, docs: Sequence[str]) -> list[float]:
        q = {_stem(w) for w in _WORD.findall(query.lower())}
        return [
            round(len(q & {_stem(w) for w in _WORD.findall(d.lower())}) / (len(q) or 1), 6)
            for d in docs
        ]
