"""FR-INT-9: archetype fallbacks, each one cited like any Hobby Schema (FR-INT-3)."""

from __future__ import annotations

import json

from syncbud_core.profiler import archetypes
from syncbud_core.profiler.extraction import LEAN_KINDS

CATEGORIES = json.loads(archetypes.DATA.read_text(encoding="utf-8"))


def test_FR_INT_9_every_category_has_an_archetype_and_every_archetype_is_built() -> None:
    assert set(archetypes.BY_CATEGORY.values()) == set(archetypes.ARTICLES)
    assert set(CATEGORIES) == set(archetypes.ARTICLES)
    name, schema = archetypes.for_category("sports")
    assert name == "sport" and schema.label == "Sport"
    assert archetypes.for_category("unknown-category")[0] == "game"


def test_FR_INT_3_every_archetype_element_is_cited_from_its_article() -> None:
    for name, title in archetypes.ARTICLES.items():
        schema = archetypes.archetype(name)
        assert len(schema.elements) >= 3, name
        url = "https://en.wikipedia.org/wiki/" + title
        for e in schema.elements:
            assert e.kind in LEAN_KINDS
            assert e.citations, (name, e.name)
            assert all(str(c.url) == url and c.passage_hash for c in e.citations), (name, e.name)
