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


def leftovers(mapped: Sequence[Sequence[float]], vecs: Sequence[Sequence[float]]) -> list[int]:
    """Indexes of the drafted ideas (`vecs`) neither in the map nor a repeat of an earlier one."""
    have, out = list(mapped), []
    for i, v in enumerate(vecs):
        if have and max(cosine(v, h) for h in have) >= DUPLICATE:
            continue
        out.append(i)
        have.append(v)
    return out[:MAX_TOPICS]


async def recover_drafted(
    sk: Skeleton, drafts: Sequence[Skeleton], embedder: Embedder, ask: Ask
) -> Skeleton:
    """D-092: consensus drops an idea only one draft names, or that drafts word differently.
    The model reviews those ideas against the map and picks at most MAX_ADDITIONS essentials,
    within MAP_CAP. The label and summary added are the draft's own, never the reviewer's."""
    room = min(MAX_ADDITIONS, MAP_CAP - len(sk.concepts))
    pool = [c for d in drafts for c in d.concepts if c[0]]
    if room <= 0 or not pool:
        return sk
    vecs = await embedder.embed([*sk.labels(), *(label for label, _ in pool)])
    mvecs, pvecs = list(vecs[: len(sk.concepts)]), vecs[len(sk.concepts) :]
    left = leftovers(mvecs, pvecs)
    if not left:
        return sk
    m = await ask(
        [f"[{i}] {label}" for i, label in enumerate(sk.labels())],
        [f"{pool[i][0]} - {pool[i][1][:120]}" for i in left],
    )
    picks = list(dict.fromkeys(int(a.topic) for a in m.additions if 0 <= int(a.topic) < len(left)))
    concepts, edges, notes = list(sk.concepts), list(sk.prereqs), list(sk.notes)
    for t in picks[:room]:
        label, summary = pool[left[t]]
        sims = [cosine(pvecs[left[t]], v) for v in mvecs]
        if sims:
            edges.append((sims.index(max(sims)), len(concepts)))
        concepts.append((label, summary))
        notes.append(f"recovered draft concept: {label[:40]}")
    return Skeleton(concepts, sk.failure_modes, edges, notes)
