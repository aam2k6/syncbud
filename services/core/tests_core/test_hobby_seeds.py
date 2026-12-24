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
    for cat, c in data.items():
        qids = [h["qid"] for h in c["hobbies"]]
        assert len(qids) == len(set(qids)), cat  # unique per card; Pokémon is on two (D-067)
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


def test_D_064_display_names_come_from_the_items_own_names() -> None:
    assert seeds.default_display("Swimming (sport)") == "Swimming"
    assert seeds.default_display("Bluey (2018 TV series)") == "Bluey"
    names = ["Association football", "association football", "football", "soccer"]
    assert seeds.valid_display("Football (soccer)", names)
    assert seeds.valid_display("Association football", names)
    assert not seeds.valid_display("Footy fun", names)
    assert not seeds.valid_display("Football (the beautiful game)", names)


def test_D_064_chips_show_friendly_names_and_keep_the_qid() -> None:
    sports = next(c for c in seeds.categories() if c["id"] == "sports")
    by_id = {s["id"]: s["label"] for s in sports["suggestions"]}
    assert by_id["Q2736"] == "Football (soccer)"  # not Wikidata's "association football"
    assert by_id["Q5849"] == "Rugby"
    every = [h for c in seeds.load().values() for h in c["hobbies"]]
    assert all(h["display"] for h in every)
    assert all(seeds.Seed(**h).name == h["display"] for h in every)


def test_D_067_pokemon_is_one_item_on_two_cards() -> None:
    owners = [c for c, v in seeds.load().items() for h in v["hobbies"] if h["display"] == "Pokémon"]
    assert owners == ["anime_manga", "games"]
    ids = {
        h["qid"] for v in seeds.load().values() for h in v["hobbies"] if h["display"] == "Pokémon"
    }
    assert ids == {"Q864"}


def test_D_067_no_card_shows_a_hobby_and_its_parent() -> None:
    for cat in seeds.load():
        shown = seeds.card(seeds.seeds(cat))
        ids = {h.qid for h in shown}
        assert len(shown) == seeds.CHIPS, cat
        assert not [h.name for h in shown if h.parent in ids], cat


def test_D_078_distinct_sub_hobbies_sit_beside_their_parent() -> None:
    cards = {c["id"]: [s["label"] for s in c["suggestions"]] for c in seeds.categories()}
    assert {"Running", "Marathon", "Mountain biking", "Bouldering"} <= set(
        cards["fitness_outdoors"]
    )
    assert {"Drone flying", "Drone racing"} <= set(cards["tech_making"])
    assert {"Baking", "Sourdough"} <= set(cards["cooking_food"])
    assert {"Painting", "Watercolour"} <= set(cards["art_craft"])
    run = next(s for s in seeds.categories() if s["id"] == "fitness_outdoors")["suggestions"][0]
    assert "Parkour" not in [f["label"] for f in run.get("follow_ups", [])]  # curated: independent


def test_D_078_akuls_review_is_applied() -> None:
    every = {h["display"] for v in seeds.load().values() for h in v["hobbies"]}
    dropped = {
        "Amateur astronomy",
        "Ornithology",
        "Grilling",
        "Ceramic art",
        "Meteorology",
        "Paleontology",
        "Bread",
        "Microcontroller",
        "Comics artist",
        "Black hole",
        "Personal computer",
        "Motorcycle",
        "YouTube",
        "Drone",
    }
    assert not dropped & every
    assert {
        "PC building",
        "Motorcycling",
        "Video creation (vlogging)",
        "Language learning",
        "Taylor Swift's music",
        "Christopher Nolan films",
        "Scale modelling",
        "Overwatch",
        "Vinland Saga",
        "Ancient Egypt",
        "Ancient Rome",
    } <= every
    assert all(len(v["hobbies"]) >= seeds.MIN_PER_CATEGORY for v in seeds.load().values())


def test_D_067_assign_parents_keeps_one_level_and_honours_curation() -> None:
    hs = [{"title": t, "qid": q} for t, q in [("A", "Q1"), ("B", "Q2"), ("C", "Q3"), ("D", "Q4")]]
    links = {"Q2": {"Q1"}, "Q3": {"Q2"}, "Q4": {"Q1"}}
    seeds.assign_parents(hs, links, {}, [["D", "A"]])
    got = {h["title"]: h.get("parent") for h in hs}
    assert got == {"A": None, "B": None, "C": "Q2", "D": None}  # B has a child, so B is general
