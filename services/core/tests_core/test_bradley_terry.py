"""FR-INT-8: preference weights are Bradley-Terry strengths from weighted pairwise choices."""

from __future__ import annotations

import itertools
import random

import pytest
from syncbud_core.profile.bradley_terry import (
    SOURCE_WEIGHT,
    Choice,
    fit,
    preference,
    reorder_choices,
)


def test_FR_INT_8_synthetic_choices_recover_the_true_ordering() -> None:
    rng = random.Random(20261223)
    true = {"climbing": 8.0, "chess": 4.0, "baking": 2.5, "jazz": 1.5, "anime": 1.0, "knit": 0.5}
    choices = []
    for a, b in itertools.combinations(true, 2):
        for _ in range(30):
            a_wins = rng.random() < true[a] / (true[a] + true[b])
            choices.append(Choice(a, b) if a_wins else Choice(b, a))
    got = fit(list(true), choices)
    assert sorted(got, key=got.__getitem__, reverse=True) == list(true)


def test_FR_INT_8_and_FR_HOB_6_no_choices_or_skips_leave_weights_equal() -> None:
    assert fit(["a", "b", "c"], []) == {"a": 1.0, "b": 1.0, "c": 1.0}
    assert preference(fit(["a", "b"], [])) == {"a": 1.0, "b": 1.0}


def test_FR_INT_8_an_override_counts_half_a_versus_choice() -> None:
    assert SOURCE_WEIGHT == {"versus": 1.0, "reorder": 1.0, "override": 0.5}
    half = SOURCE_WEIGHT["override"]
    s = fit(["a", "b"], [Choice("a", "b"), Choice("b", "a", half), Choice("b", "a", half)])
    assert s["a"] == pytest.approx(s["b"])
    s = fit(["a", "b"], [Choice("a", "b"), Choice("b", "a", half)])
    assert s["a"] > s["b"]


def test_FR_INT_8_an_unbeaten_hobby_stays_finite_and_ahead() -> None:
    s = fit(["a", "b", "c"], [Choice("a", "b")] * 5 + [Choice("a", "c")] * 5)
    assert s["a"] > s["b"] == pytest.approx(s["c"]) and s["a"] < 1e3 and s["b"] > 0
    p = preference(s)
    assert p["a"] == 1.0 and 0 < p["b"] < 1


def test_FR_INT_8_choices_for_deleted_hobbies_are_ignored() -> None:
    s = fit(["a", "b"], [Choice("a", "gone"), Choice("gone", "b"), Choice("a", "a")])
    assert s == {"a": 1.0, "b": 1.0}
    with pytest.raises(ValueError):
        fit(["a", "b"], [Choice("a", "b", 0.0)])


def test_FR_INT_8_a_reorder_is_one_choice_per_adjacent_swap() -> None:
    assert reorder_choices(["a", "b", "c", "d"], ["a", "b", "c", "d"]) == []
    moved = reorder_choices(["a", "b", "c", "d"], ["d", "a", "b", "c"])  # d moved to the top
    assert moved == [Choice("d", "c"), Choice("d", "b"), Choice("d", "a")]
    assert len(reorder_choices(["a", "b", "c"], ["c", "b", "a"])) == 3  # full reversal
    assert reorder_choices(["a", "b", "x"], ["b", "a"]) == [Choice("b", "a")]  # x was removed
    order = fit(["a", "b", "c", "d"], moved)
    assert max(order, key=order.__getitem__) == "d"
