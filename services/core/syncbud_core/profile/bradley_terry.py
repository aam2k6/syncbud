"""Preference weights as Bradley-Terry strengths fitted from weighted pairwise choices (FR-INT-8).

Model: P(i beats j) = s_i / (s_i + s_j). Fitted with Hunter's MM iteration (Hunter 2004, "MM
algorithms for generalized Bradley-Terry models"), which increases the likelihood at every
step. Each hobby also plays `PRIOR` virtual games, half won and half lost, against a fixed
reference of strength 1: strengths stay finite for a hobby that never lost (or never won), and
with no choices every strength is exactly 1, so skipping a versus pair leaves weights equal
(FR-HOB-6). Choices carry weights: versus 1.0, drawer reorder 1.0 per adjacent swap, switcher
override 0.5.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

SOURCE_WEIGHT = {"versus": 1.0, "reorder": 1.0, "override": 0.5}  # FR-INT-8
PRIOR = 1.0  # virtual games per hobby against the reference (half won, half lost)
MAX_ITER = 2000
TOL = 1e-10


@dataclass(frozen=True, slots=True)
class Choice:
    winner: str
    loser: str
    weight: float = 1.0


def fit(
    hobbies: Sequence[str], choices: Iterable[Choice], prior: float = PRIOR
) -> dict[str, float]:
    """Strength per hobby (positive; 1.0 means no evidence either way). Choices naming a hobby
    not in `hobbies` (a deleted one) or the same hobby twice are ignored."""
    ids = list(dict.fromkeys(hobbies))
    known = set(ids)
    wins = dict.fromkeys(ids, prior / 2)
    games: dict[tuple[str, str], float] = {}
    for c in choices:
        if c.winner == c.loser or c.winner not in known or c.loser not in known:
            continue
        if not c.weight > 0:
            raise ValueError(f"choice weight must be positive, got {c.weight}")
        wins[c.winner] += c.weight
        pair = (c.winner, c.loser) if c.winner < c.loser else (c.loser, c.winner)
        games[pair] = games.get(pair, 0.0) + c.weight
    s = dict.fromkeys(ids, 1.0)
    for _ in range(MAX_ITER):
        denom = {i: prior / (s[i] + 1.0) for i in ids}  # games against the reference
        for (a, b), n in games.items():
            d = n / (s[a] + s[b])
            denom[a] += d
            denom[b] += d
        new = {i: wins[i] / denom[i] for i in ids}
        delta = max((abs(new[i] - s[i]) / s[i] for i in ids), default=0.0)
        s = new
        if delta < TOL:
            break
    return s


def preference(strengths: dict[str, float]) -> dict[str, float]:
    """P in the fit score (SRS 4.4.1): each strength divided by the highest in the profile."""
    top = max(strengths.values(), default=1.0)
    return {k: v / top for k, v in strengths.items()}


def reorder_choices(before: Sequence[str], after: Sequence[str]) -> list[Choice]:
    """A drawer reorder as pairwise choices: each adjacent swap that turns `before` into `after`
    is one choice (weight 1.0) for the hobby that moved up (FR-INT-8). Hobbies present in only
    one of the orders are left out."""
    common = set(before) & set(after)
    order = [h for h in before if h in common]
    rank = {h: i for i, h in enumerate(h for h in after if h in common)}
    out: list[Choice] = []
    for end in range(len(order) - 1, 0, -1):  # bubble sort: exactly the adjacent swaps needed
        for i in range(end):
            if rank[order[i]] > rank[order[i + 1]]:
                up, down = order[i + 1], order[i]
                out.append(Choice(up, down, SOURCE_WEIGHT["reorder"]))
                order[i], order[i + 1] = up, down
    return out
