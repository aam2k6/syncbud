"""PostgresProfileStore against the migrated database (migration 0007): the same profile
session as the unit test. Run by `make test-integration`."""

from __future__ import annotations

import os

import pytest
from syncbud_api.db import PostgresUserRepository
from syncbud_core.profile import scenario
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
