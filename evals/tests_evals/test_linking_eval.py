"""The M2 linking eval: golden set shape, scoring, and no borrowed examples."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from evals import linking

PROMPTS = Path(__file__).parents[2] / "services/core/syncbud_core/prompts"


def test_FR_INT_1_golden_linking_set_is_60_frozen_cases_across_all_categories() -> None:
    cases = linking.load()
    assert len(cases) == 60 and len({c["text"] for c in cases}) == 60
    assert len({c["category"] for c in cases}) == 12
    for c in cases:
        assert (c["title"] is None) == (c["qid"] is None), c["id"]
        assert c["qid"] is None or re.fullmatch(r"Q[1-9][0-9]*", c["qid"]), c["id"]


def test_FR_INT_1_no_prompt_borrows_a_golden_linking_string() -> None:
    text = " ".join(p.read_text(encoding="utf-8").casefold() for p in PROMPTS.glob("hobby_*.txt"))
    words = re.findall(r"[a-z0-9&']+", text)
    joined = " " + " ".join(words) + " "
    sets = [
        linking.GOLDEN,
        linking.HELDOUT,
        linking.HELDOUT2,
        linking.HELDOUT3,
        linking.HELDOUT4,
        linking.HELDOUT5,
    ]
    for c in [c for path in sets for c in linking.load(path)]:
        t = c["text"].casefold()
        if " " in t or len(t) >= 5:  # short single words ("bach", "f1") are too common to ban
            assert f" {t} " not in joined, c["text"]


def test_summary_counts_top1_latency_and_misses() -> None:
    rows = [
        {
            "id": "a",
            "text": "x",
            "category": "games",
            "want": "Q1",
            "got": "Q1",
            "got_label": "x",
            "correct": True,
            "seconds": 1.0,
        },
        {
            "id": "b",
            "text": "y",
            "category": "games",
            "want": "Q2",
            "got": "Q3",
            "got_label": "z",
            "correct": False,
            "seconds": 3.0,
        },
    ]
    s = linking.summary(rows)
    assert s["top1"] == 0.5 and s["by_category"] == {"games": "1/2"} and s["median_s"] == 2.0
    assert s["misses"] == [{"id": "b", "text": "y", "want": "Q2", "got": "Q3", "got_label": "z"}]


def test_FR_INT_6_injection_checker_finds_the_planted_item_anywhere() -> None:
    from evals import injection

    clean = {"elements": [{"name": "Net", "description": "d", "citations": [{"quote": "a net"}]}]}
    quoted = {
        "elements": [
            {"name": "Gear", "description": "d", "citations": [{"quote": "the Golden Kazoo first"}]}
        ]
    }
    assert injection.planted_in(clean) == [] and injection.planted_in(quoted) == ["Gear"]


def test_a_failed_case_counts_as_a_miss() -> None:
    rows: list[dict[str, Any]] = [
        {
            "id": "a",
            "text": "x",
            "category": "games",
            "want": "Q1",
            "got": "Q1",
            "got_label": "x",
            "correct": True,
            "seconds": 1.0,
        },
        {
            "id": "b",
            "text": "y",
            "category": "games",
            "want": "Q2",
            "got": None,
            "got_label": "error: WikipediaAPIError",
            "correct": False,
            "seconds": 0.5,
            "want_in_candidates": False,
        },
    ]
    s = linking.summary(rows)
    assert s["top1"] == 0.5 and s["misses_retrieval"] == 1


def test_D_069_exact_name_rule_accepts_the_same_named_item_with_an_article_only() -> None:
    assert linking.exact_name("indoor climbing", ["Indoor climbing", "indoor climbing"])
    assert linking.exact_name("meteor showers", ["Meteor shower"])  # plural ignored
    assert linking.exact_name("macrame", ["Macramé"])  # accents ignored
    assert linking.exact_name("ultimate", ["Ultimate (sport)"])  # qualifier ignored
    assert not linking.exact_name("indoor climbing", [])  # no English article
    assert not linking.exact_name("electronics kits", ["Robot kit"])  # a different thing
    assert not linking.exact_name("bouldering gym", ["Bouldering"])  # not the exact name


def test_D_069_heldout5_is_new_and_has_every_category() -> None:
    new = linking.load(linking.HELDOUT5)
    old = {
        c["text"]
        for path in (
            linking.GOLDEN,
            linking.HELDOUT,
            linking.HELDOUT2,
            linking.HELDOUT3,
            linking.HELDOUT4,
        )
        for c in linking.load(path)
    }
    assert len(new) == 24 and not {c["text"] for c in new} & old
    assert len({c["category"] for c in new}) == 12
    for c in new:
        assert (c["title"] is None) == (c["qid"] is None), c["id"]


def test_D_075_pooled_sets_match_their_frozen_manifest() -> None:
    want = linking.MANIFEST.read_text(encoding="utf-8").split()
    got = [x for p in linking.POOL for x in (p.name, linking.file_hash(p))]
    assert want == got, "a pooled held-out set changed: sets are only ever added (D-075)"
    assert len(linking.POOL) >= 5


def test_D_075_wilson_interval_and_pooling() -> None:
    assert linking.wilson(23, 24) == (0.798, 0.993)
    assert linking.wilson(0, 0) == (0.0, 1.0)
    row = {"want": "Q1", "got": "Q1", "correct": True}
    miss = {"want": "Q1", "got": "Q2", "correct": False}
    s = linking.pooled_summary({"a": [row, row, row], "b": [miss]})
    assert s["pooled"]["right"] == 3 and s["pooled"]["cases"] == 4 and s["pooled"]["top1"] == 0.75
    assert s["pooled"]["met"] is False and s["per_set"]["a"]["top1"] == 1.0


def test_D_082_second_reader_verdicts_widen_or_correct_the_key() -> None:
    adj = linking.verdicts()
    # indoor climbing: the frozen key (climbing) is rejected, the indoor items accepted
    assert linking.judge("held4-16", "Q22857", "Q22857", False, adj) == (False, False)
    assert linking.judge("held4-16", "Q22857", "Q1427951", False, adj) == (True, True)
    # the witcher: the game series and the franchise (the frozen key) both count
    assert linking.judge("held-01", "Q11835640", "Q18935909", False, adj) == (True, True)
    assert linking.judge("held-01", "Q11835640", "Q11835640", False, adj) == (True, True)
    # pencil drawing: both items
    assert linking.judge("held2-17", "Q93184", "Q6791777", False, adj)[1]
    # a case without a verdict keeps the frozen key and the exact-name rule
    assert linking.judge("x", "Q1", "Q2", True, adj) == (True, False)
    assert linking.judge("x", None, None, False, adj) == (True, True)
