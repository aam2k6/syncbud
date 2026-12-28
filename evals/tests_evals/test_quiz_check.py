"""D-104: the quiz checker's report counts what it claims to count."""

from __future__ import annotations

from evals.quiz_check import score


def test_D_104_an_unanswered_question_is_dropped_and_listed() -> None:
    labels = ["ok", "ok", "wrong", "several_right", "borderline"]
    rows = [{"n": i, "correct": 0, "label": x} for i, x in enumerate(labels)]
    s = score(rows, [{0}, None, {1}, {0}, {0, 1}])
    assert s["dropped"] == {
        "borderline": "1/1",
        "ok": "1/2",
        "several_right": "0/1",
        "wrong": "1/1",
    }
    assert (s["unfair_caught"], s["unfair"], s["unfair_left"]) == (1, 2, 1)
    assert (s["good_dropped"], s["good"], s["kept"], s["unanswered"]) == (1, 2, 2, [1])
