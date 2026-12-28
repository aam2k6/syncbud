"""Compiled-graph cache keyed by the canonical aim embedding (FR-AIM-5, cosine >= 0.92)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ..retrieval.embed import cosine

CACHE_MATCH = 0.92


@dataclass
class InMemoryCompileCache:
    rows: list[tuple[str, list[float], dict[str, Any]]] = field(default_factory=list)

    async def lookup(self, vector: Sequence[float]) -> dict[str, Any] | None:
        best = max(
            ((cosine(vector, v), k, r) for k, v, r in self.rows),
            default=None,
            key=lambda x: (x[0], x[1]),
        )
        return {**best[2], "key": best[1]} if best is not None and best[0] >= CACHE_MATCH else None

    async def store(self, key: str, vector: Sequence[float], result: dict[str, Any]) -> None:
        self.rows = [row for row in self.rows if row[0] != key]
        self.rows.append((key, list(vector), result))
