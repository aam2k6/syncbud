"""The learner's hobby profile rows (SRS 9.1 user_hobbies, pairwise_choices; FR-INT-5)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

STATUSES = ("resolving", "ready", "thin_sources", "not_found")
SOURCES = ("onboarding", "drawer", "switcher")


def now() -> datetime:
    return datetime.now(UTC)


@dataclass(slots=True)
class ProfileHobby:
    id: uuid.UUID
    user_id: uuid.UUID
    label: str
    node_path: list[uuid.UUID]  # L0..L3 hobby_node ids
    status: str
    source: str
    weight: float = 1.0  # raw Bradley-Terry strength
    position: int = 0  # the learner's order in the drawer
    removed_at: datetime | None = None
    created_at: datetime = field(default_factory=now)
    updated_at: datetime = field(default_factory=now)
    picked_qid: str | None = None  # the search result the learner chose (D-128)
    asked_for: str | None = None  # the words looked up; the label can be renamed (D-128)


@dataclass(frozen=True, slots=True)
class StoredChoice:
    winner: uuid.UUID
    loser: uuid.UUID
    source: str  # versus | reorder | override
    weight: float
