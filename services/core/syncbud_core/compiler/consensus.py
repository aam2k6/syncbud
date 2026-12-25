"""Self-consistency across candidate graphs (FR-AIM-4).

Concepts from all candidates are clustered by embedding (cosine >= 0.85, greedy, in a fixed
order). A cluster is kept when at least 2 candidates contribute; an edge is kept when at least
2 candidates have it between the same two clusters. If consensus leaves fewer than 5 concepts,
or fewer than 60% of a typical (median) draft's concepts, the candidate that agrees most with
the others is used instead (logged as a fallback). D-028: three ungrounded binary-search drafts
named the same ideas differently ("Middle Index" / "Middle Index Calculation"), consensus kept
5 of 22 clusters and the map lost "sorted input" and "logarithmic time".
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ..retrieval.embed import Embedder, cosine
from .skeleton import MAP_CAP, MIN_CONCEPTS, Skeleton

SAME_CONCEPT = 0.85
# Run 2 review (Akul): reworded copies of one failure mode from different drafts ("Confusing" /
# "Swapping" P(A|B) with P(B|A), 0.879) are one mode. On run 2's 7 aims every such copy scored
# >= 0.879 and the closest distinct pair 0.856 (midpoint off-by-one vs overflow): D-086.
SAME_FAILURE_MODE = 0.87
MAX_FAILURE_MODES = 8
MIN_VOTES = 2
MIN_KEPT_SHARE = 0.6  # D-028: of the median draft's concept count


@dataclass(frozen=True, slots=True)
class Consensus:
    skeleton: Skeleton
    fallback: bool
    kept: int
    clusters: int


async def consensus(candidates: Sequence[Skeleton], embedder: Embedder) -> Consensus:
    if len(candidates) == 1:
        one = await _dedupe(candidates[0], embedder)
        return Consensus(one, True, len(one.concepts), len(one.concepts))
    members: list[tuple[int, int, str, str]] = [
        (ci, i, label, summary)
        for ci, c in enumerate(candidates)
        for i, (label, summary) in enumerate(c.concepts)
    ]
    vecs = await embedder.embed([label for _, _, label, _ in members])
    # greedy clustering against each cluster's first member (stable: candidate then index order)
    cluster_of: dict[tuple[int, int], int] = {}
    heads: list[int] = []  # member index of each cluster's head
    for mi, (ci, i, _, _) in enumerate(members):
        best, best_sim = None, SAME_CONCEPT
        for k, h in enumerate(heads):
            sim = cosine(vecs[mi], vecs[h])
            if sim >= best_sim and not any(
                cluster_of.get((ci, j)) == k for j in range(len(candidates[ci].concepts)) if j != i
            ):
                best, best_sim = k, sim
        if best is None:
            heads.append(mi)
            best = len(heads) - 1
        cluster_of[(ci, i)] = best
    votes: dict[int, set[int]] = {}
    for (ci, _), k in cluster_of.items():
        votes.setdefault(k, set()).add(ci)
    kept = [k for k in range(len(heads)) if len(votes[k]) >= MIN_VOTES]
    median = sorted(len(c.concepts) for c in candidates)[len(candidates) // 2]
    if len(kept) < MIN_CONCEPTS or len(kept) < MIN_KEPT_SHARE * median:
        best_ci = max(
            range(len(candidates)), key=lambda ci: (_agreement(ci, cluster_of, votes), -ci)
        )
        chosen = await _dedupe(candidates[best_ci].truncate(MAP_CAP), embedder)
        return Consensus(chosen, True, len(kept), len(heads))
    # order kept clusters by mean relative position in the candidates (foundations first)
    pos: dict[int, list[float]] = {}
    for (ci, i), k in cluster_of.items():
        pos.setdefault(k, []).append(i / max(len(candidates[ci].concepts) - 1, 1))
    if len(kept) > MAP_CAP:  # D-042: keep the best-supported clusters, foundations on ties
        kept = sorted(kept, key=lambda k: (-len(votes[k]), sum(pos[k]) / len(pos[k]), k))
        kept = kept[:MAP_CAP]
    kept.sort(key=lambda k: (sum(pos[k]) / len(pos[k]), k))
    new_index = {k: j for j, k in enumerate(kept)}
    concepts = []
    for k in kept:
        _, _, label, summary = members[heads[k]]
        concepts.append((label, summary))
    edge_votes: dict[tuple[int, int], set[int]] = {}
    for ci, c in enumerate(candidates):
        for a, b in c.prereqs:
            ka, kb = cluster_of.get((ci, a)), cluster_of.get((ci, b))
            if ka in new_index and kb in new_index and ka != kb:
                edge_votes.setdefault((new_index[ka], new_index[kb]), set()).add(ci)
    edges = sorted(e for e, v in edge_votes.items() if len(v) >= MIN_VOTES)
    fms = await dedupe_failure_modes(_failure_modes(candidates, cluster_of, new_index), embedder)
    sk = Skeleton(concepts, fms, edges, [f"consensus kept {len(kept)} of {len(heads)} clusters"])
    return Consensus(sk, False, len(kept), len(heads))


def _agreement(ci: int, cluster_of: dict[tuple[int, int], int], votes: dict[int, set[int]]) -> int:
    return sum(len(votes[k]) for (c, _), k in cluster_of.items() if c == ci)


def _failure_modes(
    candidates: Sequence[Skeleton],
    cluster_of: dict[tuple[int, int], int],
    new_index: dict[int, int],
) -> list[tuple[str, list[int]]]:
    """Keep each failure mode whose concepts survive; exact repeats dropped (first wins).
    Reworded repeats are merged by `dedupe_failure_modes`, which also applies the cap."""
    out: dict[str, tuple[str, list[int]]] = {}
    for ci, c in enumerate(candidates):
        for label, idx in c.failure_modes:
            mapped = sorted(
                {new_index[k] for i in idx if (k := cluster_of.get((ci, i))) in new_index}
            )
            if mapped and label.lower() not in out:
                out[label.lower()] = (label, mapped[:5])
    return list(out.values())


async def dedupe_failure_modes(
    fms: Sequence[tuple[str, list[int]]], embedder: Embedder
) -> list[tuple[str, list[int]]]:
    """Merge failure modes that say the same thing in other words (cosine >= SAME_FAILURE_MODE
    with a kept one): the first label stays, the concepts are united (at most 5). The cap
    applies after merging, so a distinct mode takes the place a repeat would have used."""
    if len(fms) < 2:
        return list(fms)[:MAX_FAILURE_MODES]
    vecs = await embedder.embed([label for label, _ in fms])
    kept: list[tuple[str, list[int]]] = []
    kept_vecs: list[list[float]] = []
    for (label, idx), v in zip(fms, vecs, strict=True):
        same = next(
            (k for k, kv in enumerate(kept_vecs) if cosine(v, kv) >= SAME_FAILURE_MODE), None
        )
        if same is None:
            kept.append((label, list(idx)))
            kept_vecs.append(v)
        else:
            head, head_idx = kept[same]
            kept[same] = (head, sorted({*head_idx, *idx})[:5])
    return kept[:MAX_FAILURE_MODES]


async def _dedupe(sk: Skeleton, embedder: Embedder) -> Skeleton:
    fms = await dedupe_failure_modes(sk.failure_modes, embedder)
    if fms == list(sk.failure_modes):
        return sk
    return Skeleton(sk.concepts, fms, sk.prereqs, sk.notes)
