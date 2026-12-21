"""A graph skeleton: concepts, failure modes and prerequisite edges by index."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

MIN_CONCEPTS = 5
MAX_CONCEPTS = 40
_URLISH = re.compile(r"[a-z][a-z0-9+.-]*://", re.I)


def clean_text(s: str, limit: int) -> str:
    """Collapse whitespace, remove anything URL-like (FR-UI-6), cut to the schema limit."""
    s = _URLISH.sub("", " ".join(str(s).split()))
    return s[:limit].strip()


@dataclass(slots=True)
class Skeleton:
    concepts: list[tuple[str, str]]  # (label, summary)
    failure_modes: list[tuple[str, list[int]]] = field(default_factory=list)
    prereqs: list[tuple[int, int]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # what validation repaired, for logs

    @classmethod
    def from_model(cls, m: Any) -> Skeleton:
        concepts = [(clean_text(c.label, 120), clean_text(c.summary, 280)) for c in m.concepts]
        fms = [
            (clean_text(f.label, 120), [int(i.root) for i in f.concepts]) for f in m.failure_modes
        ]
        edges = [(int(e.from_), int(e.to)) for e in m.prereqs]
        return cls(concepts, fms, edges)

    def labels(self) -> list[str]:
        return [label for label, _ in self.concepts]
