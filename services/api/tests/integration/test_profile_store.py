"""PostgresProfileStore against the migrated database (migration 0007): the same profile
session as the unit test. Run by `make test-integration`."""

from __future__ import annotations

import os
import uuid
from datetime import timedelta

import pytest
from syncbud_api.db import PostgresUserRepository
from syncbud_core.profile import scenario
from syncbud_core.profile.models import ProfileHobby, now
from syncbud_core.profile.store import PostgresProfileStore

URL = os.environ.get("SYNCBUD_INTEGRATION_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="SYNCBUD_INTEGRATION_DATABASE_URL not set")


async def test_FR_INT_5_FR_INT_8_profile_session_on_postgres() -> None:
    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresProfileStore.from_url(URL)
    try:
        user = await users.create_guest()
        await scenario.run(store, user.id)
    finally:
        await store.dispose()
        await users.dispose()


async def test_D_128_hobbies_still_waiting_are_found_with_the_picked_item() -> None:
    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresProfileStore.from_url(URL)
    try:
        user = await users.create_guest()
        old, node = now() - timedelta(minutes=10), [uuid.uuid4()]
        for label, status, at, gone in (
            ("waits", "resolving", old, None),
            ("new", "resolving", now(), None),
            ("done", "ready", old, None),
            ("removed", "resolving", old, now()),
            ("ancient", "resolving", now() - timedelta(days=31), None),
        ):
            await store.add_hobby(
                ProfileHobby(
                    uuid.uuid4(),
                    user.id,
                    label,
                    node,
                    status,
                    "drawer",
                    removed_at=gone,
                    created_at=at,
                    updated_at=at,
                    picked_qid="Q718",
                    asked_for="Chess",
                )
            )
        rows = await store.waiting_hobbies(timedelta(minutes=5), timedelta(days=30))
        mine = [(h.label, h.picked_qid, h.asked_for) for h in rows if h.user_id == user.id]
        assert mine == [("waits", "Q718", "Chess")]
        for h in await store.hobbies(user.id):
            await store.update_hobby(h.id, status="ready")
    finally:
        await store.dispose()
        await users.dispose()
