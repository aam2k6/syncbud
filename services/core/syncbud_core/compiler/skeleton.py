"""A graph skeleton: concepts, failure modes and prerequisite edges by index."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

MIN_CONCEPTS = 5
MAX_CONCEPTS = 40  # schema (FR-AIM-2: 5 to 40)
# D-042: at most this many concepts come from the model (consensus plus coverage additions),
# so recall cannot rise just by listing more. About twice the largest golden list of
# essentials (7). Headings of the learner's own uploads are exempt (FR-AIM-3).
MAP_CAP = 15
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

    def truncate(self, n: int) -> Skeleton:
        """The first n concepts (foundations come first), with the edges and failure-mode
        links among them; a failure mode left with no concept is dropped."""
        if len(self.concepts) <= n:
            return self
        fms = [(lab, [i for i in idx if i < n]) for lab, idx in self.failure_modes]
        return Skeleton(
            self.concepts[:n],
            [(lab, idx) for lab, idx in fms if idx],
            [(a, b) for a, b in self.prereqs if a < n and b < n],
            [*self.notes, f"capped at {n} of {len(self.concepts)} concepts"],
        )

    def labels(self) -> list[str]:
        return [label for label, _ in self.concepts]
