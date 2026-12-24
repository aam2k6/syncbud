"""PostgresHobbyCache against migration 0007: the same scenario as the unit test."""

from __future__ import annotations

import os
import uuid

import pytest
from syncbud_core.profiler.cache import PostgresHobbyCache, scenario

URL = os.environ.get("SYNCBUD_INTEGRATION_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="SYNCBUD_INTEGRATION_DATABASE_URL not set")


async def test_FR_INT_4_cache_on_postgres() -> None:
    assert URL
    cache = PostgresHobbyCache.from_url(URL)
    try:  # a fresh made-up QID per run: the database outlives test runs
        await scenario(cache, f"Q9{uuid.uuid4().int % 10**9}")
    finally:
        await cache.dispose()
