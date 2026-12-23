"""FR-HOB-2: at least 30 pre-resolved Wikidata hobbies per category, from the curated list."""

from __future__ import annotations

import re

import yaml
from syncbud_core.profiler import seeds
from syncbud_core.profiler.linking import CATEGORY_HINT

QID = re.compile(r"^Q[1-9][0-9]*$")


def test_FR_HOB_2_every_category_has_30_resolved_seeds_with_unique_items() -> None:
    data = seeds.load()
    assert set(data) == set(CATEGORY_HINT)
    qids = [h["qid"] for c in data.values() for h in c["hobbies"]]
    assert len(qids) == len(set(qids))
    for cat, c in data.items():
        assert len(c["hobbies"]) >= seeds.MIN_PER_CATEGORY, cat
        for h in c["hobbies"]:
            assert QID.match(h["qid"]) and h["label"] and h["title"], (cat, h)


def test_FR_HOB_2_resolved_file_follows_the_curated_source() -> None:
    src = yaml.safe_load(seeds.SOURCE.read_text(encoding="utf-8"))
    data = seeds.load()
    for cat, c in data.items():
        titles = src[cat]["titles"]
        got = [h["title"] for h in c["hobbies"]]
        assert set(got) <= set(titles), cat  # nothing added by hand
        assert got == [t for t in titles if t in set(got)], cat  # chip order kept


def test_FR_HOB_2_cards_show_twelve_capitalised_chips() -> None:
    cards = seeds.categories()
    assert len(cards) == 12
    games = next(c for c in cards if c["id"] == "games")
    assert len(games["suggestions"]) == seeds.CHIPS
    assert games["suggestions"][0] == {
        "id": "Q718",
        "label": "Chess",
        "description": "strategy board game",
    }
