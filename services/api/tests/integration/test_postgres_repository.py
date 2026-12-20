"""Integration tests against a migrated Postgres (run by `make test-integration`).

Skipped unless SYNCBUD_INTEGRATION_DATABASE_URL points at a database that has
had `alembic upgrade head` applied, as the compose stack does.
"""

from __future__ import annotations

import os

import pytest
from syncbud_api.db import OnboardingRun, PostgresUserRepository

URL = os.environ.get("SYNCBUD_INTEGRATION_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="SYNCBUD_INTEGRATION_DATABASE_URL not set")


async def test_guest_roundtrip_and_onboarding_completion() -> None:
    assert URL
    repo = PostgresUserRepository.from_url(URL)
    try:
        assert await repo.ping()
        user = await repo.create_guest()
        fetched = await repo.get(user.id)
        assert fetched is not None and fetched.kind == "guest"
        assert fetched.onboarding_completed_at is None
        await repo.record_onboarding(
            OnboardingRun(user.id, {"aim": 10}, ["versus"], 1, False, completed=True)
        )
        done = await repo.get(user.id)
        assert done is not None and done.onboarding_completed_at is not None
    finally:
        await repo.dispose()
