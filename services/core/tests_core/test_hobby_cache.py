"""FR-INT-4: hobby schemas cached globally by Wikidata item and depth; stale after 30 days."""

from __future__ import annotations

from syncbud_core.profiler.cache import InMemoryHobbyCache, scenario


async def test_FR_INT_4_cache_hit_for_the_second_learner_and_30_day_refresh() -> None:
    await scenario(InMemoryHobbyCache(), "Q718")
