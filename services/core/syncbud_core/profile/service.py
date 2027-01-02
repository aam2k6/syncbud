"""The hobby profile: at most 10 active hobbies, preference weights from pairwise choices
(FR-INT-8), soft delete with an optional history purge, and the profile hash (HobbyProfile)."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Collection, Sequence

from .bradley_terry import SOURCE_WEIGHT, Choice, fit, reorder_choices
from .models import SOURCES, STATUSES, ProfileHobby, StoredChoice, now
from .store import ProfileStore

MAX_ACTIVE = 10  # SRS 9.1: at most 10 active hobbies per learner
MAX_LABEL = 80


class ProfileFullError(ValueError):
    """The learner already has MAX_ACTIVE hobbies: remove one first."""


class UnknownHobbyError(LookupError):
    """The hobby is not an active hobby of this learner."""


def profile_hash(hobbies: Sequence[ProfileHobby]) -> str:
    """sha256 over sorted (id, node_path, status, removed_at) (HobbyProfile.profile_hash):
    the selector's cache key changes whenever the usable profile does."""
    rows = sorted(
        [
            str(h.id),
            [str(n) for n in h.node_path],
            h.status,
            h.removed_at.isoformat() if h.removed_at else None,
        ]
        for h in hobbies
    )
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


class ProfileService:
    def __init__(self, store: ProfileStore) -> None:
        self.store = store

    async def active(self, user_id: uuid.UUID) -> list[ProfileHobby]:
        return await self.store.hobbies(user_id)

    async def _get(self, user_id: uuid.UUID, hobby_id: uuid.UUID) -> ProfileHobby:
        for h in await self.store.hobbies(user_id):
            if h.id == hobby_id:
                return h
        raise UnknownHobbyError(str(hobby_id))

    async def add(
        self,
        user_id: uuid.UUID,
        label: str,
        node_path: Sequence[uuid.UUID],
        source: str,
        status: str = "resolving",
        other_items: Collection[uuid.UUID] = (),
        picked_qid: str | None = None,
    ) -> ProfileHobby:
        """Add a hobby at the end of the learner's order. The same hobby (same L1 node, or the
        same label for an unlinked one) is not added twice: the existing row is returned.
        `other_items`: hobbies known to be a different item, so a shared label is no match
        (chess the game, Chess the musical; FR-HOB-3)."""
        if source not in SOURCES or status not in STATUSES:
            raise ValueError(f"bad source or status: {source!r}, {status!r}")
        label = " ".join(label.split())[:MAX_LABEL]
        if not label or not 1 <= len(node_path) <= 4:
            raise ValueError("a hobby needs a label and a node path of 1 to 4 nodes")
        rows = await self.store.hobbies(user_id)
        for h in rows:
            # the same L1 item, whichever category card it came from (D-067)
            same_node = (
                len(h.node_path) > 1 and len(node_path) > 1 and h.node_path[1] == node_path[1]
            )
            same_label = h.label.casefold() == label.casefold() and h.id not in other_items
            if same_node or same_label:
                return h
        if len(rows) >= MAX_ACTIVE:
            raise ProfileFullError(f"at most {MAX_ACTIVE} hobbies")
        h = ProfileHobby(
            uuid.uuid4(),
            user_id,
            label,
            list(node_path),
            status,
            source,
            position=max((r.position for r in rows), default=-1) + 1,
            picked_qid=picked_qid,
            asked_for=label,
        )
        await self.store.add_hobby(h)
        await self.refit(user_id)
        return h

    async def versus(self, user_id: uuid.UUID, winner: uuid.UUID, loser: uuid.UUID) -> None:
        """An onboarding versus result (weight 1.0). A skip records nothing (FR-HOB-6)."""
        await self._choose(user_id, winner, loser, "versus")

    async def override(self, user_id: uuid.UUID, chosen: uuid.UUID, over: uuid.UUID) -> None:
        """The learner switched to `chosen` from the selector's pick (weight 0.5)."""
        await self._choose(user_id, chosen, over, "override")

    async def _choose(
        self, user_id: uuid.UUID, winner: uuid.UUID, loser: uuid.UUID, source: str
    ) -> None:
        if winner == loser:
            raise ValueError("a hobby cannot be chosen over itself")
        await self._get(user_id, winner)
        await self._get(user_id, loser)
        choice = StoredChoice(winner, loser, source, SOURCE_WEIGHT[source])
        await self.store.add_choices(user_id, [choice])
        await self.refit(user_id)

    async def reorder(self, user_id: uuid.UUID, order: Sequence[uuid.UUID]) -> int:
        """The drawer's new order: one choice per adjacent swap (FR-INT-8). Returns the
        number of choices recorded."""
        rows = await self.store.hobbies(user_id)
        before = [h.id for h in rows]
        if sorted(map(str, order)) != sorted(map(str, before)):
            raise ValueError("a reorder must list every active hobby exactly once")
        by_str = {str(i): i for i in before}
        swaps = reorder_choices([str(i) for i in before], [str(i) for i in order])
        await self.store.add_choices(
            user_id,
            [StoredChoice(by_str[c.winner], by_str[c.loser], "reorder", c.weight) for c in swaps],
        )
        await self.store.set_positions(user_id, list(order))
        await self.refit(user_id)
        return len(swaps)

    async def go_deeper(
        self,
        user_id: uuid.UUID,
        hobby_id: uuid.UUID,
        node_id: uuid.UUID,
        parent_id: uuid.UUID | None,
        label: str,
    ) -> ProfileHobby:
        """FR-PROF-2: the hobby moves to a child chip of its deepest node (L2, then L3)."""
        h = await self._get(user_id, hobby_id)
        if len(h.node_path) < 2 or parent_id != h.node_path[-1] or len(h.node_path) >= 4:
            raise ValueError("that chip is not one level below this hobby")
        path = [*h.node_path, node_id]
        await self.store.update_hobby(hobby_id, node_path=path, label=label, status="resolving")
        return await self._get(user_id, hobby_id)

    async def rename(self, user_id: uuid.UUID, hobby_id: uuid.UUID, label: str) -> ProfileHobby:
        label = " ".join(label.split())[:MAX_LABEL]
        if not label:
            raise ValueError("a hobby needs a label")
        await self._get(user_id, hobby_id)
        await self.store.update_hobby(hobby_id, label=label)
        return await self._get(user_id, hobby_id)

    async def remove(self, user_id: uuid.UUID, hobby_id: uuid.UUID, purge: bool = False) -> None:
        """Soft delete; `purge` also deletes the hobby's pairwise history."""
        await self._get(user_id, hobby_id)
        await self.store.remove_hobby(hobby_id, now(), purge)
        await self.refit(user_id)

    async def refit(self, user_id: uuid.UUID) -> dict[uuid.UUID, float]:
        rows = await self.store.hobbies(user_id)
        ids = [str(h.id) for h in rows]
        choices = [
            Choice(str(c.winner), str(c.loser), c.weight) for c in await self.store.choices(user_id)
        ]
        strengths = fit(ids, choices)  # choices of removed hobbies are ignored
        weights = {h.id: strengths[str(h.id)] for h in rows}
        await self.store.set_weights(user_id, weights)
        return weights
