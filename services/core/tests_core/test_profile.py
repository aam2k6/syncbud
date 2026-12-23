"""FR-INT-5 and FR-INT-8 through the profile service (in-memory store)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from syncbud_core.profile import scenario
from syncbud_core.profile.models import ProfileHobby
from syncbud_core.profile.service import ProfileService, UnknownHobbyError, profile_hash
from syncbud_core.profile.store import InMemoryProfileStore


async def test_FR_INT_5_FR_INT_8_profile_session() -> None:
    await scenario.run(InMemoryProfileStore(), uuid.uuid4())


async def test_FR_INT_8_choices_need_two_active_hobbies_of_the_same_learner() -> None:
    store = InMemoryProfileStore()
    svc = ProfileService(store)
    me, other = uuid.uuid4(), uuid.uuid4()
    a = await svc.add(me, "Chess", [uuid.uuid4()], "onboarding")
    theirs = await svc.add(other, "Go", [uuid.uuid4()], "onboarding")
    with pytest.raises(UnknownHobbyError):
        await svc.versus(me, a.id, theirs.id)
    with pytest.raises(ValueError):
        await svc.versus(me, a.id, a.id)
    with pytest.raises(ValueError):
        await svc.reorder(me, [a.id, theirs.id])
    with pytest.raises(ValueError):
        await svc.add(me, "Go", [uuid.uuid4()], "nowhere")


def test_profile_hash_follows_the_schema_definition() -> None:
    hid, node = uuid.uuid4(), uuid.uuid4()
    h = ProfileHobby(hid, uuid.uuid4(), "Chess", [node], "ready", "onboarding")
    base = profile_hash([h])
    assert len(base) == 64 and profile_hash([h]) == base
    h.weight = 3.0  # weights are not part of the hash
    assert profile_hash([h]) == base
    h.status = "thin_sources"
    assert profile_hash([h]) != base
    h.status, h.removed_at = "ready", datetime(2026, 12, 23, tzinfo=UTC)
    assert profile_hash([h]) != base
