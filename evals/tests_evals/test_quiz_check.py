"""D-104: the quiz checker's report counts what it claims to count."""

from __future__ import annotations

from collections import Counter

from evals.quiz_check import SAMPLE, SECOND, agreed, agreed_run, read, score


def test_D_104_only_questions_both_readers_agree_on_are_gated() -> None:
    rows = agreed(read(SAMPLE), read(SECOND))
    assert Counter(q["gate"] for q in rows) == {"good": 38, "unfair": 11, "disputed": 11}


def test_D_104_the_bar() -> None:
    rows = agreed(read(SAMPLE), read(SECOND))
    perfect: list[set[int] | None] = [
        {q["correct"]} if q["gate"] != "unfair" else set[int]() for q in rows
    ]
    assert score(rows, perfect)["meets_bar"] is True
    unfair = [i for i, q in enumerate(rows) if q["gate"] == "unfair"]
    good = [i for i, q in enumerate(rows) if q["gate"] == "good"]

    def changed(idx: list[int], value: str) -> dict[str, object]:
        got: list[set[int] | None] = list(perfect)
        for i in idx:
            got[i] = {"kept": {rows[i]["correct"]}, "dropped": set[int](), "none": None}[value]
        return score(rows, got)

    assert changed(unfair[:3], "kept")["meets_bar"] is True
    assert changed(unfair[:4], "kept")["meets_bar"] is False
    assert changed(good[:2], "dropped")["meets_bar"] is True
    assert changed(good[:3], "dropped")["meets_bar"] is False
    gone = changed(good[:1], "none")  # one unanswered question: dropped, listed, not a pass
    assert gone["meets_bar"] is False and gone["unanswered"] == [rows[good[0]]["n"]]
    assert score(rows[:59], perfect[:59])["meets_bar"] is False


def test_D_104_only_the_agreed_run_can_meet_the_bar() -> None:
    assert agreed_run("strong", 7, 100) and agreed_run("strong", 7, 101)
    assert not agreed_run("", 7, 100)
    assert not agreed_run("strong", 4, 100) and not agreed_run("strong", 7, 102)
