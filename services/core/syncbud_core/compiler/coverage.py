"""Retrieval-anchored coverage check (ADR-002 option 3, D-023).

The section headings of the aim's sources (Wikipedia pages and uploads) are candidate concepts.
Headings that no concept already matches go to the model, which picks the ones that are
essential for the aim. Picking from a fixed list is easier for a small model than recalling
every concept unaided. Additions are placed after their nearest existing concept.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from ..retrieval.embed import Embedder, cosine
from .skeleton import MAP_CAP, MAX_CONCEPTS, Skeleton, clean_text

MAX_TOPICS = 40  # schema: topic index <= 39
MAX_ADDITIONS = 5  # schema: maxItems
TOPIC_MATCH = 0.6  # FR-AIM-3's heading match: a topic this close to a concept is covered
DUPLICATE = 0.85  # FR-AIM-4's node identity: an addition this close to a concept is dropped

# Headings that are never concepts: structure, history and reference sections.
_GENERIC = frozenset(
    {
        "history", "examples", "example", "applications", "application", "overview", "proof",
        "proofs", "implementation", "implementations", "variants", "variations", "definition",
        "definitions", "introduction", "background", "properties", "generalizations",
        "generalisations", "uses", "usage", "performance", "analysis", "description",
        "terminology", "etymology", "in popular culture", "criticism", "limitations",
        "related concepts", "library support", "summary", "biography", "early life",
        "legacy", "works", "publications", "honours", "awards", "personal life", "death",
        "software", "algorithm", "algorithms", "theory", "method", "methods", "statement",
        "interpretations", "formal definition", "motivation", "discussion", "applications in",
        "contents", "glossary", "list", "notation", "further reading", "see also",
    }
)  # fmt: skip
_NUM = re.compile(r"^[\d.\s]+")


def candidate_topics(topics: Sequence[str], aim: str) -> list[str]:
    """Clean, de-duplicated headings that could name a concept, at most MAX_TOPICS."""
    out: dict[str, str] = {}
    aim_l = aim.lower()
    for t in topics:
        c = clean_text(_NUM.sub("", t), 120)
        key = c.lower()
        if len(c) < 3 or key in _GENERIC or key in out or key == aim_l:
            continue
        out[key] = c
    return list(out.values())[:MAX_TOPICS]


Ask = Callable[[list[str], list[str]], Awaitable[Any]]  # (concept lines, topics) -> model


async def cover_topics(
    sk: Skeleton, topics: Sequence[str], aim: str, embedder: Embedder, ask: Ask
) -> Skeleton:
    """Add up to MAX_ADDITIONS essential concepts picked from uncovered source topics."""
    cands = candidate_topics(topics, aim)
    room = min(MAX_ADDITIONS, MAP_CAP - len(sk.concepts))  # D-042
    if not cands or room <= 0:
        return sk
    lines = [f"{label}. {summary}" for label, summary in sk.concepts]
    vecs = await embedder.embed([*lines, *cands])
    cvecs, tvecs = vecs[: len(lines)], vecs[len(lines) :]
    open_topics = [
        t
        for t, tv in zip(cands, tvecs, strict=True)
        if not cvecs or max(cosine(tv, cv) for cv in cvecs) < TOPIC_MATCH
    ]
    if not open_topics:
        return sk
    m = await ask([f"[{i}] {label}" for i, (label, _) in enumerate(sk.concepts)], open_topics)
    picks = [
        (clean_text(a.label, 120), clean_text(a.summary, 280))
        for a in m.additions
        if 0 <= int(a.topic) < len(open_topics) and clean_text(a.label, 120)
    ][:room]
    if not picks:
        return sk
    pvecs = await embedder.embed([f"{label}. {summary}" for label, summary in picks])
    concepts, edges, notes = list(sk.concepts), list(sk.prereqs), list(sk.notes)
    all_vecs = list(cvecs)
    for (label, summary), pv in zip(picks, pvecs, strict=True):
        if len(concepts) >= MAX_CONCEPTS:
            break
        sims = [cosine(pv, v) for v in all_vecs]
        if sims and max(sims) >= DUPLICATE:
            continue
        concepts.append((label, summary))
        all_vecs.append(pv)
        if sims:
            edges.append((sims.index(max(sims)), len(concepts) - 1))
        notes.append(f"added source concept: {label[:40]}")
    return Skeleton(concepts, sk.failure_modes, edges, notes)
