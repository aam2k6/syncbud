"""Storage of hobby profiles: a protocol, an in-memory store (unit tests) and Postgres
(migration 0007)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from .models import ProfileHobby, StoredChoice, now


class ProfileStore(Protocol):
    async def hobbies(
        self, user_id: uuid.UUID, include_removed: bool = False
    ) -> list[ProfileHobby]: ...
    async def add_hobby(self, h: ProfileHobby) -> None: ...
    async def waiting_hobbies(
        self, older_than: timedelta, newer_than: timedelta
    ) -> list[ProfileHobby]:
        """Hobbies of all learners still "resolving", newest first: last changed
        longer ago than `older_than` but within `newer_than` (D-128)."""
        ...

    async def update_hobby(self, hobby_id: uuid.UUID, **fields: Any) -> None: ...
    async def set_positions(self, user_id: uuid.UUID, order: Sequence[uuid.UUID]) -> None: ...
    async def set_weights(self, user_id: uuid.UUID, weights: dict[uuid.UUID, float]) -> None: ...
    async def remove_hobby(self, hobby_id: uuid.UUID, at: datetime, purge: bool) -> None: ...
    async def add_choices(self, user_id: uuid.UUID, choices: Sequence[StoredChoice]) -> None: ...
    async def choices(self, user_id: uuid.UUID) -> list[StoredChoice]: ...


_FIELDS = {"label", "node_path", "status", "weight"}


class InMemoryProfileStore:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, ProfileHobby] = {}
        self.pairs: dict[uuid.UUID, list[StoredChoice]] = {}

    async def hobbies(
        self, user_id: uuid.UUID, include_removed: bool = False
    ) -> list[ProfileHobby]:
        rows = [
            h
            for h in self.rows.values()
            if h.user_id == user_id and (include_removed or h.removed_at is None)
        ]
        return sorted(rows, key=lambda h: (h.position, h.created_at))

    async def add_hobby(self, h: ProfileHobby) -> None:
        self.rows[h.id] = h

    async def waiting_hobbies(
        self, older_than: timedelta, newer_than: timedelta
    ) -> list[ProfileHobby]:
        rows = [
            h
            for h in self.rows.values()
            if h.status == "resolving"
            and h.removed_at is None
            and now() - newer_than < h.updated_at < now() - older_than
        ]
        return sorted(rows, key=lambda h: h.created_at, reverse=True)

    async def update_hobby(self, hobby_id: uuid.UUID, **fields: Any) -> None:
        if set(fields) - _FIELDS:
            raise ValueError(f"cannot update {sorted(set(fields) - _FIELDS)}")
        h = self.rows[hobby_id]
        for k, v in fields.items():
            setattr(h, k, v)
        h.updated_at = now()

    async def set_positions(self, user_id: uuid.UUID, order: Sequence[uuid.UUID]) -> None:
        for i, hid in enumerate(order):
            if self.rows[hid].user_id == user_id:
                self.rows[hid].position = i

    async def set_weights(self, user_id: uuid.UUID, weights: dict[uuid.UUID, float]) -> None:
        for hid, w in weights.items():
            if self.rows[hid].user_id == user_id:
                self.rows[hid].weight = w

    async def remove_hobby(self, hobby_id: uuid.UUID, at: datetime, purge: bool) -> None:
        h = self.rows[hobby_id]
        h.removed_at = h.updated_at = at
        if purge:
            self.pairs[h.user_id] = [
                c for c in self.pairs.get(h.user_id, []) if hobby_id not in (c.winner, c.loser)
            ]

    async def add_choices(self, user_id: uuid.UUID, choices: Sequence[StoredChoice]) -> None:
        self.pairs.setdefault(user_id, []).extend(choices)

    async def choices(self, user_id: uuid.UUID) -> list[StoredChoice]:
        return list(self.pairs.get(user_id, []))


_COLS = (
    "id, user_id, label, node_path, status, source, weight, position, removed_at, "
    "created_at, updated_at, picked_qid, asked_for"
)


def _hobby(r: Any) -> ProfileHobby:
    return ProfileHobby(
        r.id,
        r.user_id,
        r.label,
        list(r.node_path),
        r.status,
        r.source,
        r.weight,
        r.position,
        r.removed_at,
        r.created_at,
        r.updated_at,
        r.picked_qid,
        r.asked_for,
    )


class PostgresProfileStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @classmethod
    def from_url(cls, url: str, pool_size: int = 5) -> PostgresProfileStore:
        return cls(create_async_engine(url, pool_size=pool_size, pool_pre_ping=True))

    async def dispose(self) -> None:
        await self._engine.dispose()

    async def hobbies(
        self, user_id: uuid.UUID, include_removed: bool = False
    ) -> list[ProfileHobby]:
        where = "" if include_removed else " AND removed_at IS NULL"
        async with self._engine.connect() as c:
            rows = await c.execute(
                text(
                    f"SELECT {_COLS} FROM user_hobbies WHERE user_id = :u{where} "  # noqa: S608
                    "ORDER BY position, created_at"
                ),
                {"u": user_id},
            )
            return [_hobby(r) for r in rows]

    async def waiting_hobbies(
        self, older_than: timedelta, newer_than: timedelta
    ) -> list[ProfileHobby]:
        async with self._engine.connect() as c:
            rows = await c.execute(
                text(
                    f"SELECT {_COLS} FROM user_hobbies WHERE status = 'resolving' "  # noqa: S608
                    "AND removed_at IS NULL "
                    "AND updated_at < now() - make_interval(secs => :o) "
                    "AND updated_at > now() - make_interval(secs => :n) ORDER BY created_at DESC"
                ),
                {"o": older_than.total_seconds(), "n": newer_than.total_seconds()},
            )
            return [_hobby(r) for r in rows]

    async def add_hobby(self, h: ProfileHobby) -> None:
        async with self._engine.begin() as c:
            await c.execute(
                text(
                    f"INSERT INTO user_hobbies ({_COLS}) VALUES (:id, :u, :l, :p, :st, :so, :w, "  # noqa: S608
                    ":pos, :r, :c, :up, :q, :a)"
                ),
                {
                    "id": h.id,
                    "u": h.user_id,
                    "l": h.label,
                    "p": h.node_path,
                    "st": h.status,
                    "so": h.source,
                    "w": h.weight,
                    "pos": h.position,
                    "r": h.removed_at,
                    "c": h.created_at,
                    "up": h.updated_at,
                    "q": h.picked_qid,
                    "a": h.asked_for,
                },
            )

    async def update_hobby(self, hobby_id: uuid.UUID, **fields: Any) -> None:
        if not fields or set(fields) - _FIELDS:
            raise ValueError(f"cannot update {sorted(set(fields) - _FIELDS) or 'nothing'}")
        sets = ", ".join(f"{k} = :{k}" for k in sorted(fields))  # names from _FIELDS only
        async with self._engine.begin() as c:
            await c.execute(
                text(f"UPDATE user_hobbies SET {sets}, updated_at = now() WHERE id = :id"),  # noqa: S608
                {**fields, "id": hobby_id},
            )

    async def set_positions(self, user_id: uuid.UUID, order: Sequence[uuid.UUID]) -> None:
        async with self._engine.begin() as c:
            for i, hid in enumerate(order):
                await c.execute(
                    text(
                        "UPDATE user_hobbies SET position = :p, updated_at = now() "
                        "WHERE id = :id AND user_id = :u"
                    ),
                    {"p": i, "id": hid, "u": user_id},
                )

    async def set_weights(self, user_id: uuid.UUID, weights: dict[uuid.UUID, float]) -> None:
        async with self._engine.begin() as c:
            for hid, w in weights.items():
                await c.execute(
                    text("UPDATE user_hobbies SET weight = :w WHERE id = :id AND user_id = :u"),
                    {"w": w, "id": hid, "u": user_id},
                )

    async def remove_hobby(self, hobby_id: uuid.UUID, at: datetime, purge: bool) -> None:
        async with self._engine.begin() as c:
            await c.execute(
                text("UPDATE user_hobbies SET removed_at = :at, updated_at = :at WHERE id = :id"),
                {"at": at, "id": hobby_id},
            )
            if purge:
                await c.execute(
                    text(
                        "DELETE FROM pairwise_choices "
                        "WHERE winner_hobby_id = :id OR loser_hobby_id = :id"
                    ),
                    {"id": hobby_id},
                )

    async def add_choices(self, user_id: uuid.UUID, choices: Sequence[StoredChoice]) -> None:
        if not choices:
            return
        async with self._engine.begin() as c:
            for ch in choices:
                await c.execute(
                    text(
                        "INSERT INTO pairwise_choices (id, user_id, winner_hobby_id, "
                        "loser_hobby_id, source, weight) VALUES (:id, :u, :w, :l, :s, :wt)"
                    ),
                    {
                        "id": uuid.uuid4(),
                        "u": user_id,
                        "w": ch.winner,
                        "l": ch.loser,
                        "s": ch.source,
                        "wt": ch.weight,
                    },
                )

    async def choices(self, user_id: uuid.UUID) -> list[StoredChoice]:
        async with self._engine.connect() as c:
            rows = await c.execute(
                text(
                    "SELECT winner_hobby_id, loser_hobby_id, source, weight FROM pairwise_choices "
                    "WHERE user_id = :u ORDER BY created_at, id"
                ),
                {"u": user_id},
            )
            return [StoredChoice(r[0], r[1], r[2], r[3]) for r in rows]
