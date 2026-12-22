"""Graph validation and deterministic repair (FR-AIM-2, FR-AIM-3).

Checks: 5-40 concepts, unique labels, valid indexes, prereqs form a DAG, every node reachable
(one weakly connected graph, so a learner path from the foundations reaches every concept),
every failure mode links to at least one concept, and upload headings covered (>= 80% of
headings with a concept at cosine >= 0.6). Repairs are deterministic, so a recorded LLM reply
always compiles to the same graph.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import networkx as nx

from ..retrieval.embed import Embedder, cosine
from .skeleton import MAX_CONCEPTS, MIN_CONCEPTS, Skeleton, clean_text

HEADING_MATCH = 0.6
HEADING_COVERAGE = 0.8


@dataclass(frozen=True, slots=True)
class Report:
    ok: bool
    problems: list[str]


def check(sk: Skeleton) -> Report:
    problems: list[str] = []
    n = len(sk.concepts)
    if not MIN_CONCEPTS <= n <= MAX_CONCEPTS:
        problems.append(f"concept count {n} outside {MIN_CONCEPTS}-{MAX_CONCEPTS}")
    if len({label.lower() for label in sk.labels()}) != n:
        problems.append("duplicate concept labels")
    if any(not (0 <= a < n and 0 <= b < n) or a == b for a, b in sk.prereqs):
        problems.append("prereq index out of range or self-loop")
    g = _graph(sk)
    if not nx.is_directed_acyclic_graph(g):
        problems.append("prereqs contain a cycle")
    if n and not nx.is_weakly_connected(g):
        problems.append("graph is not connected")
    if any(not idx or any(not 0 <= i < n for i in idx) for _, idx in sk.failure_modes):
        problems.append("failure mode without a valid concept link")
    return Report(not problems, problems)


def _graph(sk: Skeleton) -> nx.DiGraph:
    g = nx.DiGraph()
    g.add_nodes_from(range(len(sk.concepts)))
    n = len(sk.concepts)
    g.add_edges_from((a, b) for a, b in sk.prereqs if 0 <= a < n and 0 <= b < n and a != b)
    return g


def repair(sk: Skeleton) -> Skeleton:
    """Fix structure without an LLM: dedupe, drop bad edges, break cycles, connect parts."""
    notes = list(sk.notes)
    # 1. dedupe labels (keep first), remap indexes
    keep: list[int] = []
    seen: dict[str, int] = {}
    remap: dict[int, int] = {}
    for i, (label, _) in enumerate(sk.concepts):
        key = label.lower()
        if not label or key in seen:
            if label:
                remap[i] = remap[seen[key]]
            notes.append(f"dropped duplicate or empty concept {i}")
            continue
        seen[key] = i
        remap[i] = len(keep)
        keep.append(i)
    concepts = [sk.concepts[i] for i in keep][:MAX_CONCEPTS]
    n = len(concepts)

    def m(i: int) -> int | None:
        j = remap.get(i)
        return j if j is not None and j < n else None

    edges: list[tuple[int, int]] = []
    for a, b in sk.prereqs:
        ma, mb = m(a), m(b)
        if ma is None or mb is None or ma == mb or (ma, mb) in edges:
            continue
        edges.append((ma, mb))
    # 2. break cycles: drop backward edges (from a later concept to an earlier one) inside cycles
    g = nx.DiGraph()
    g.add_nodes_from(range(n))
    g.add_edges_from(edges)
    while not nx.is_directed_acyclic_graph(g):
        cycle = nx.find_cycle(g)
        a, b = max(cycle, key=lambda e: (e[0] - e[1], e[0]))  # most backward edge
        g.remove_edge(a, b)
        notes.append(f"removed cycle edge {a}->{b}")
    # 3. connect components: each later part hangs off the closest earlier concept. The two
    #    nodes were in different components, so the new forward edge cannot close a cycle.
    if n:
        comps = sorted((set(c) for c in nx.weakly_connected_components(g)), key=min)
        connected = set(comps[0])
        for comp in comps[1:]:
            root = min(comp)
            anchor = max(v for v in connected if v < root)
            g.add_edge(anchor, root)
            connected |= comp
            notes.append(f"connected {root} after {anchor}")
    edges = sorted(g.edges())
    fms = []
    for label, idx in sk.failure_modes:
        mapped = sorted({j for i in idx if (j := m(i)) is not None})
        if mapped and label:
            fms.append((label, mapped[:5]))
        else:
            notes.append(f"dropped failure mode without concepts: {label[:40]}")
    return Skeleton(concepts, fms[:15], edges, notes)


async def cover_headings(sk: Skeleton, headings: Sequence[str], embedder: Embedder) -> Skeleton:
    """FR-AIM-3: when uploads exist, >= 80% of their headings must match a concept (cos >= 0.6).
    Missing headings become concepts, placed after the most similar existing concept."""
    hs = [h for h in dict.fromkeys(clean_text(h, 120) for h in headings) if h][:60]
    if not hs:
        return sk
    labels = [f"{label}. {summary}" for label, summary in sk.concepts]
    vecs = await embedder.embed([*labels, *hs])
    cvecs, hvecs = vecs[: len(labels)], vecs[len(labels) :]
    missing = []
    for h, hv in zip(hs, hvecs, strict=True):
        sims = [cosine(hv, cv) for cv in cvecs]
        if not sims or max(sims) < HEADING_MATCH:
            missing.append((h, sims.index(max(sims)) if sims else None))
    if len(hs) - len(missing) >= HEADING_COVERAGE * len(hs):
        return sk
    concepts, edges, notes = list(sk.concepts), list(sk.prereqs), list(sk.notes)
    for h, near in missing:
        if len(concepts) >= MAX_CONCEPTS:
            break
        concepts.append((h, f"{h}, as covered in your uploaded material."[:280]))
        if near is not None:
            edges.append((near, len(concepts) - 1))
        notes.append(f"added heading concept: {h[:40]}")
    return Skeleton(concepts, sk.failure_modes, edges, notes)


async def heading_coverage(sk: Skeleton, headings: Sequence[str], embedder: Embedder) -> float:
    hs = [h for h in headings if h.strip()]
    if not hs:
        return 1.0
    vecs = await embedder.embed([*(f"{a}. {b}" for a, b in sk.concepts), *hs])
    cvecs, hvecs = vecs[: len(sk.concepts)], vecs[len(sk.concepts) :]
    hit = sum(1 for hv in hvecs if max(cosine(hv, cv) for cv in cvecs) >= HEADING_MATCH)
    return hit / len(hs)
