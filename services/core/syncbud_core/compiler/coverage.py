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

import networkx as nx
import structlog

from ..retrieval.embed import Embedder, cosine
from .consensus import MAX_FAILURE_MODES, same_idea, same_wording
from .skeleton import MAP_CAP, MAX_CONCEPTS, Skeleton, clean_text

log = structlog.get_logger()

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
    if len(out) > MAX_TOPICS:  # the schema's topic index stops at 39
        log.info("compile.recover_truncated", dropped=len(out) - MAX_TOPICS)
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
    picks = picks[:room]
    if not picks:
        return sk
    concepts, notes = list(sk.concepts), list(sk.notes)
    for t in picks:
        concepts.append(pool[left[t]])
        notes.append(f"recovered draft concept: {pool[left[t]][0][:40]}")
    # each drafted idea -> the map concept it names. Cosine alone joins siblings ("... of Supply" /
    # "... of Demand" 0.924) and a wrong link locks a lesson, so the wording must match too.
    all_vecs = [*mvecs, *(pvecs[left[t]] for t in picks)]
    names: list[int | None] = []
    for (label, _), v in zip(pool, pvecs, strict=True):
        sims = [
            cosine(v, w) if same_idea(label, concepts[k][0]) else 0.0
            for k, w in enumerate(all_vecs)
        ]
        best = sims.index(max(sims))
        names.append(best if sims[best] >= DUPLICATE else None)
    new = range(len(mvecs), len(concepts))
    edges = _drafted_edges(sk.prereqs, drafts, names, new)
    for j in new:  # no draft links it to the map, even through another: after its nearest concept
        g = nx.Graph(edges)
        linked = nx.node_connected_component(g, j) if j in g else {j}
        if mvecs and min(linked) >= len(mvecs):
            sims = [cosine(all_vecs[j], v) for v in mvecs]
            edges.append((sims.index(max(sims)), j))
    fms = _drafted_failure_modes(sk.failure_modes, drafts, names, new)
    return Skeleton(concepts, fms, edges, notes)


def _by_draft(
    drafts: Sequence[Skeleton], names: Sequence[int | None]
) -> list[tuple[Skeleton, list[int | None]]]:
    """Each draft with the map index of each of its concepts (`names` runs over all drafts,
    unlabelled concepts left out)."""
    it = iter(names)
    return [(d, [next(it) if label else None for label, _ in d.concepts]) for d in drafts]


def _drafted_edges(
    have: Sequence[tuple[int, int]],
    drafts: Sequence[Skeleton],
    names: Sequence[int | None],
    new: range,
) -> list[tuple[int, int]]:
    """The map's edges plus the drafts' own prerequisites of the recovered concepts, so a
    recovered basic comes before the ideas that need it. An edge that would close a cycle with
    the map's voted edges is left out."""
    g = nx.DiGraph(list(have))
    out = list(have)
    for d, idx in _by_draft(drafts, names):
        for a, b in d.prereqs:
            if not (0 <= a < len(idx) and 0 <= b < len(idx)):
                continue
            x, y = idx[a], idx[b]
            if x is None or y is None or x == y or (x, y) in out or (x not in new and y not in new):
                continue
            if g.has_node(x) and g.has_node(y) and nx.has_path(g, y, x):
                continue
            g.add_edge(x, y)
            out.append((x, y))
    return out


def _drafted_failure_modes(
    have: Sequence[tuple[str, list[int]]],
    drafts: Sequence[Skeleton],
    names: Sequence[int | None],
    new: range,
) -> list[tuple[str, list[int]]]:
    """The map's failure modes, all kept, with the drafts' links to recovered concepts restored:
    a mode the map already has gains the concept (at most 5 a mode); a mode lost with its concept
    comes back, at most one per recovered concept that has none, so a full list cannot crowd it
    out."""
    out = [(label, list(idx)) for label, idx in have]
    lost: list[tuple[str, list[int]]] = []
    full: list[
        tuple[list[int], list[int]]
    ] = []  # (concepts of a full mode, recovered ones left out)
    for d, at in _by_draft(drafts, names):
        for label, idx in d.failure_modes:
            mapped = {k for i in idx if 0 <= i < len(at) and (k := at[i]) is not None}
            back = sorted(k for k in mapped if k in new)
            if not back:
                continue
            known = next((o for o in out if same_wording(o[0], label)), None)
            if known is None:
                lost.append((label, [*back, *sorted(mapped - set(back))][:5]))
                continue
            for k in back:
                if k not in known[1] and len(known[1]) < 5:
                    known[1].append(k)
            full.append((known[1], [k for k in back if k not in known[1]]))
    for j in new:
        if any(j in idx for _, idx in out):
            continue
        mode = next((m for m in lost if j in m[1] and m not in out), None)
        if mode is not None:
            out.append(mode)
        elif at_limit := [idx for idx, left in full if j in left]:
            # Its drafted modes already list 5 concepts each. One of those makes room only if it
            # was not recovered itself and has another mode, so nobody loses their last one.
            swap = next(
                (
                    (idx, i)
                    for idx in at_limit
                    for i in reversed(idx)
                    if i not in new and sum(i in other for _, other in out) > 1
                ),
                None,
            )
            if swap is None:
                log.info("compile.failure_mode_full", concept=j)
            else:
                swap[0][swap[0].index(swap[1])] = j
    return out[: MAX_FAILURE_MODES + len(new)]
