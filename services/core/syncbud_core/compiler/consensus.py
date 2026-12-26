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
        return Consensus(
            candidates[0], True, len(candidates[0].concepts), len(candidates[0].concepts)
        )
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
        return Consensus(candidates[best_ci].truncate(MAP_CAP), True, len(kept), len(heads))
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
    fms = _failure_modes(candidates, cluster_of, new_index)
    sk = Skeleton(concepts, fms, edges, [f"consensus kept {len(kept)} of {len(heads)} clusters"])
    return Consensus(sk, False, len(kept), len(heads))


def _agreement(ci: int, cluster_of: dict[tuple[int, int], int], votes: dict[int, set[int]]) -> int:
    return sum(len(votes[k]) for (c, _), k in cluster_of.items() if c == ci)


def _failure_modes(
    candidates: Sequence[Skeleton],
    cluster_of: dict[tuple[int, int], int],
    new_index: dict[int, int],
) -> list[tuple[str, list[int]]]:
    """Keep each failure mode whose concepts survive; dedupe by label (first wins). Reworded
    repeats are merged later, when the map is built (`dedupe_failure_modes`, D-086)."""
    out: dict[str, tuple[str, list[int]]] = {}
    for ci, c in enumerate(candidates):
        for label, idx in c.failure_modes:
            mapped = sorted(
                {new_index[k] for i in idx if (k := cluster_of.get((ci, i))) in new_index}
            )
            if mapped and label.lower() not in out:
                out[label.lower()] = (label, mapped[:5])
    return list(out.values())[:MAX_FAILURE_MODES]


# D-086 (reviews 1 and 2): cosine alone merges labels that differ by one key word ("lower" /
# "upper bound" 0.964, "P(A and B)" / "P(B|A)" 0.994), and a flat list of generic words merges
# opposites ("Ignoring friction" / "Assuming friction"). Two labels merge only when every
# difference swaps a word for one with the same meaning here (same group, after a light stem);
# only articles may be added or dropped.
_SAME_MEANING = [
    frozenset(["confus", "swap", "mix", "mistak", "misread", "misinterpret", "misunderstand"]),
    frozenset(["ignor", "omit", "forget", "neglect", "overlook", "miss", "skip"]),
    frozenset(["effect", "impact"]),
    frozenset(["comput", "calcul"]),
]
_ARTICLES = frozenset(["a", "an", "the"])


def _same_meaning(x: str, y: str) -> bool:
    return x == y or any(x in g and y in g for g in _SAME_MEANING)


def _tokens(label: str) -> list[str]:
    import re

    return [_stem(t) for t in re.findall(r"\w+|[^\w\s]", label.lower())]


def _stem(t: str) -> str:
    for suf in ("ation", "ing", "ed", "es", "s", "e"):
        if len(t) > len(suf) + 2 and t.endswith(suf):
            t = t[: -len(suf)]
            if suf in ("ing", "ed") and len(t) > 2 and t[-1] == t[-2]:
                t = t[:-1]  # swapping -> swap, omitted -> omit
            return t
    return t


def same_wording(a: str, b: str) -> bool:
    """Every difference between the two (in order) swaps words of the same meaning one for one,
    or adds or drops an article."""
    import difflib

    ta, tb = _tokens(a), _tokens(b)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=ta, b=tb, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        xs, ys = (
            [t for t in ta[i1:i2] if t not in _ARTICLES],
            [t for t in tb[j1:j2] if t not in _ARTICLES],
        )
        if len(xs) != len(ys) or not all(_same_meaning(x, y) for x, y in zip(xs, ys, strict=True)):
            return False
    return True


# Words that never tell two concepts apart; any other differing word may name a sibling.
_FILLER = frozenset(
    {"what", "is", "are", "definition", "concept", "basic", "basics", "overview",
     "introduction", "meaning"}
)  # fmt: skip
_SPELLINGS = {
    "vs": "versus", "&": "and", "1st": "first", "2nd": "second", "3rd": "third",
    "impact": "effect", "computation": "calculation",
}  # fmt: skip


def _idea_words(text: str) -> list[str]:
    """Content words in order. Only plurals are folded ("Rate" / "Rating" stay apart)."""
    import re

    out = []
    for w in re.findall(r"\w+|[^\w\s?.,:;()'\"\u2018\u2019-]", text.lower()):
        if len(w) > 4 and w.endswith("ies"):
            w = w[:-3] + "y"
        elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
            w = w[:-1]
        w = _SPELLINGS.get(w, w)
        if w not in _FILLER:
            out.append(w)
    return out


def same_idea(a: str, b: str) -> bool:
    """The two concept labels say the same thing: the same content words in the same order, or
    turned around one "of" / "in" ("Shifts in Supply" / "Supply Shifts"). Order matters:
    "P(A|B)" / "P(B|A)" and "Binary to Decimal" / "Decimal to Binary" are different ideas, and a
    wrong link locks a lesson, while a lost link only falls back to the nearest concept."""
    import re

    def parts(label: str) -> list[list[str]]:
        # hosted models write non-breaking hyphens; "A" stays when it is a name ("Vitamin A")
        t = re.sub(r"[\u2010-\u2015]", "-", label)
        t = re.sub(r"^(a|an|the)\s+", "", t.strip(), flags=re.IGNORECASE)
        t = re.sub(r"(?<=\s)(a|an|the)\s+", "", t)
        return [_idea_words(x) for x in re.split(r"\s+(?:of|in)\s+", t, flags=re.IGNORECASE)]

    pa, pb = parts(a), parts(b)
    wa, wb = [w for x in pa for w in x], [w for x in pb for w in x]
    if not wa or not wb:
        return False
    if wa == wb:
        return True
    if len(pa) == 2 and len(pb) == 1:
        return pa[1] + pa[0] == wb
    if len(pb) == 2 and len(pa) == 1:
        return pb[1] + pb[0] == wa
    return False


async def dedupe_failure_modes(
    fms: Sequence[tuple[str, list[int]]], embedder: Embedder
) -> list[tuple[str, list[int]]]:
    """Merge failure modes that say the same thing in other words: cosine >= SAME_FAILURE_MODE
    with a kept one AND only generic words differ (`same_wording`). The first label stays; its
    concepts come first, then the merged ones' (at most 5). Runs when the map is built, after
    every prompt that lists failure modes, so recorded prompts do not change."""
    if len(fms) < 2:
        return [(label, list(idx)) for label, idx in fms]
    vecs = await embedder.embed([label for label, _ in fms])
    kept: list[tuple[str, list[int]]] = []
    kept_vecs: list[list[float]] = []
    for (label, idx), v in zip(fms, vecs, strict=True):
        same = next(
            (
                k
                for k, kv in enumerate(kept_vecs)
                if cosine(v, kv) >= SAME_FAILURE_MODE and same_wording(kept[k][0], label)
            ),
            None,
        )
        if same is None:
            kept.append((label, list(idx)))
            kept_vecs.append(v)
        else:
            head, head_idx = kept[same]
            kept[same] = (head, [*head_idx, *(i for i in idx if i not in head_idx)][:5])
    return kept
