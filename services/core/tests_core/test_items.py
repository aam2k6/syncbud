"""D-094: check questions with two right choices, from Akul's Ramayana test (2026-12-27)."""

from __future__ import annotations

import json
import uuid
from collections import Counter
from typing import Any

import pytest
from syncbud_core.compiler.items import (
    also_right,
    catch_all,
    names_a_position,
    only_letters,
    right_choice,
    same_number_once,
    stands_out,
    unlabelled,
    worked_out,
)
from syncbud_core.compiler.pipeline import Deps, compile_aim
from syncbud_core.learning import Loop, shuffled
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.llm.transport import ChatReply
from syncbud_core.retrieval.embed import HashEmbedder
from syncbud_core.store import Concept, InMemoryLearningStore
from syncbud_core.testing import FakeKernels, FakeLLM, ground

CAST = [
    ("Rama", "is a main character in", "Ramayana"),
    ("Sita", "is a main character in", "Ramayana"),
    ("Ravana", "is a main character in", "Ramayana"),
    ("Ravana", "kidnaps", "Sita"),
]


@pytest.mark.parametrize(
    ("prompt", "choices", "correct", "other"),
    [
        (
            "Which character is a main character in the Ramayana?",
            ["Rama", "Hanuman", "Krishna", "Sita"],
            0,
            "Sita",
        ),
        # one right choice: nobody else on the list is a main character
        (
            "Which of these is a main character in the Ramayana?",
            ["Ravana", "Arjuna", "Karna"],
            0,
            None,
        ),
        # Rama is a main character too, but that is not what is asked
        ("Who kidnaps Sita in the story?", ["Rama", "Ravana", "Hanuman"], 1, None),
        # a negated question: the other choices are meant to fit
        (
            "Which character is not a main character in the Ramayana?",
            ["Sita", "Rama", "Hanuman"],
            1,
            None,
        ),
    ],
)
def test_D_094_a_question_with_two_right_choices_is_found(
    prompt: str, choices: list[str], correct: int, other: str | None
) -> None:
    assert also_right(prompt, choices, correct, CAST) == other


def test_D_094_the_object_side_counts_too() -> None:
    facts = [("Plants", "release", "oxygen"), ("Plants", "release", "water vapour")]
    choices: list[Any] = ["nitrogen", "oxygen", "water vapour"]
    assert also_right("What do plants release?", choices, 1, facts) == "water vapour"


async def test_D_094_an_unfair_question_never_reaches_the_map() -> None:
    fair = {"prompt": "Who kidnaps Sita?", "choices": ["Rama", "Ravana", "Hanuman"]}
    unfair = {"prompt": "Who is a main character in the Ramayana?", "choices": ["Rama", "Sita"]}

    class Ramayana(FakeLLM):
        async def complete(self, req: Any) -> Any:
            reply = await super().complete(req)
            out = json.loads(reply.text)
            if req.schema_name == "ConceptDetails":
                for c in out["concepts"]:
                    c["relations"] = [
                        {"subject": s, "relation": r, "object": o, "essential": True}
                        for s, r, o in CAST
                    ]
            elif req.schema_name == "RubricItems":
                third = {"choices": [*unfair["choices"], "Krishna"]}
                out["items"] = [
                    {**fair, "correct": 1, "why": "He does."},
                    {**unfair, **third, "correct": 0, "why": "He is."},
                    {**fair, "prompt": "Who takes Sita away?", "correct": 1, "why": "He does."},
                    {**fair, "prompt": "Who?", "correct": 1, "why": "It is the second choice."},
                    {  # D-100: the prompt forbids catch-all choices, but models write them
                        "prompt": "Who helps Rama?",
                        "choices": ["Hanuman", "Sugriva", "All of the above"],
                        "correct": 0,
                        "why": "They do.",
                    },
                ]
            return ChatReply(json.dumps(out))

    router = Router(
        RouterConfig(local=Provider("local", "ollama_chat/test", hosted=False)), Ramayana()
    )
    deps = Deps(router, HashEmbedder(), ground, FakeKernels(), InMemoryLearningStore())
    res = await compile_aim(deps, "Ramayana")
    assert res.items
    for qs in res.items.values():
        assert [q["prompt"] for q in qs] == ["Who kidnaps Sita?", "Who takes Sita away?"]


MCQ = {"prompt": "Who kidnaps Sita?", "choices": ["Ravana", "Rama", "Hanuman", "Lakshmana"]}


def test_D_100_the_right_answer_moves_around_and_stays_right() -> None:
    mcq = {**MCQ, "correct": 0, "why": "He does."}
    places = Counter[int]()
    for seed in range(400):
        out = shuffled(mcq, seed)
        assert out["choices"][out["correct"]] == "Ravana"
        assert sorted(out["choices"]) == sorted(MCQ["choices"])
        assert out == shuffled(mcq, seed)  # the same item always looks the same
        places[out["correct"]] += 1
    assert mcq["choices"] == MCQ["choices"]  # the saved map is not changed
    assert set(places) == {0, 1, 2, 3} and min(places.values()) > 60  # 100 each if even


@pytest.mark.parametrize("right", [0, 2])
def test_D_100_a_catch_all_choice_in_an_older_map_stays_last(right: int) -> None:
    choices = ["x", "y", "All of the above"]
    mcq = {"prompt": "p", "choices": choices, "correct": right, "why": ""}
    for seed in range(30):
        out = shuffled(mcq, seed)
        assert out["choices"][-1] == "All of the above"
        assert out["choices"][out["correct"]] == choices[right]


def rubric_concept(mcq: list[dict[str, Any]], aim: uuid.UUID, *facts: str) -> Concept:
    rel = [
        {"id": f, "subject": f, "relation": "is", "object": "true", "order": k, "essential": True}
        for k, f in enumerate(facts)
    ]
    return Concept(uuid.uuid4(), aim, "c0", 0, "Sita", "", "rubric", {}, rel, [], mcq)


def open_card(view: dict[str, Any]) -> dict[str, Any]:
    card: dict[str, Any] = view["a2ui"][-1]["updateComponents"]["components"][0]
    return card


async def test_D_100_the_learner_is_checked_against_the_order_they_saw() -> None:
    store, user, places = InMemoryLearningStore(), uuid.uuid4(), Counter[str]()
    loop = Loop(store, FakeKernels())
    for k in range(40):
        c = rubric_concept([{**MCQ, "correct": 0, "why": "He does."}], uuid.uuid4())
        store.concept_rows[c.id] = c
        view = await loop.start(user, c)
        assert open_card(await loop.start(user, c)) == open_card(view)  # reopening: same order
        shown = {o["label"]: o["id"] for o in open_card(view)["answer"]["options"]}
        places[shown["Ravana"]] += 1
        item = uuid.UUID(open_card(view)["item_id"])
        pick = "Ravana" if k % 2 else "Rama"
        verdict = (await loop.act(user, item, "submit_answer", shown[pick]))["verdict"]
        assert verdict["correct"] is (pick == "Ravana") and verdict["expected"] == "Ravana"
    assert len(places) == 4


@pytest.mark.parametrize("right", [4, -1, "1", None])
async def test_D_100_a_broken_stored_question_does_not_lock_the_concept(right: Any) -> None:
    store, user = InMemoryLearningStore(), uuid.uuid4()
    good = {"prompt": "Who is brave?", "choices": ["Hanuman", "x"], "correct": 0, "why": ""}
    c = rubric_concept([{**MCQ, "correct": right, "why": ""}, good], uuid.uuid4())
    assert open_card(await Loop(store, FakeKernels()).start(user, c))["prompt"] == "Who is brave?"


async def test_D_100_the_answer_to_a_graph_question_is_not_listed_above_it() -> None:
    store, user, aim = InMemoryLearningStore(), uuid.uuid4(), uuid.uuid4()
    mine = rubric_concept([], aim, "Gravity", "Mass")
    for c in (mine, rubric_concept([], aim, "Iron", "Gold", "Tin")):
        store.concept_rows[c.id] = c
    view = await Loop(store, FakeKernels()).start(user, mine)
    labels = {o["label"] for o in open_card(view)["answer"]["options"]}
    assert labels & {"Gravity is true", "Mass is true"}
    assert view["relations"] and not labels & set(view["relations"])


@pytest.mark.parametrize(
    ("choice", "yes"),
    [
        ("All of the  above.", True),
        ("All the above", True),
        ("None of these", True),
        ("None are correct", True),
        ("Any of the options", True),
        ("None", False),  # a Python value
        ("None of these reactions need light", False),
        ("Both of these curves shift right", False),
        ("All living things need water", False),
    ],
)
def test_D_100_catch_all_wording(choice: str, yes: bool) -> None:
    assert catch_all(choice) is yes


@pytest.mark.parametrize(
    ("choices", "why", "yes"),
    [
        (["x", "y"], "This matches the second choice.", True),
        (["x", "y"], "The answer is choice 1.", True),
        (["x", "y", "z", "Both A and C"], "", True),
        (["That either A or B occurs", "That A occurs"], "P(A or B) adds both.", False),
        (["x", "y"], "The first law is about inertia.", False),
    ],
)
def test_D_100_a_question_that_names_a_position_keeps_its_order(
    choices: list[str], why: str, yes: bool
) -> None:
    assert names_a_position("p", choices, why) is yes
    if yes:
        mcq = {"prompt": "p", "choices": choices, "correct": 1, "why": why}
        assert all(shuffled(mcq, s) == mcq for s in range(20))


def test_D_100_written_in_labels_are_removed_only_when_they_number_the_list() -> None:
    assert unlabelled(["A: slow", "B: fast", "C: even"]) == ["slow", "fast", "even"]
    assert unlabelled(["1) slow", "2) fast"]) == ["slow", "fast"]
    kept = ["a: b", "c: d", "ratio 1: 2"]
    assert unlabelled(kept) == kept


def test_D_105_a_right_choice_that_stands_out() -> None:
    assert stands_out(["a", "much longer", "b"], 1)
    assert not stands_out(["a", "much longer", "b"], 0)
    assert not stands_out(["same", "size", "b"], 0)  # a tie gives nothing away


async def test_D_105_questions_that_give_themselves_away_come_last() -> None:
    def q(p: str, right: str) -> dict[str, Any]:
        return {"prompt": p, "choices": [right, "bbbb", "cccc"], "correct": 0, "why": ""}

    class Quiz(FakeLLM):
        async def complete(self, req: Any) -> Any:
            if req.schema_name != "RubricItems":
                return await super().complete(req)
            qs = [q("Q0?", "a long one"), q("Q1?", "aaaa"), q("Q2?", "longest one"), q("Q3?", "a")]
            return ChatReply(json.dumps({"items": qs}))

    router = Router(RouterConfig(local=Provider("local", "m", hosted=False)), Quiz())
    deps = Deps(router, HashEmbedder(), ground, FakeKernels(), InMemoryLearningStore())
    res = await compile_aim(deps, "Understand Bayes' theorem")
    assert res.items
    for qs in res.items.values():
        assert [x["prompt"] for x in qs] == ["Q1?", "Q3?", "Q0?", "Q2?"]


def test_D_112_letters_and_equal_numbers_are_no_choices() -> None:
    assert only_letters("What is binary search?", ["A", "B", "C"])
    assert only_letters("How does a stack work?", ["b.", "a.", "c."])
    assert not only_letters("With legs a and b, which side is longest?", ["a", "b", "c"])
    assert not only_letters("Which vitamin helps you see?", ["A", "C", "D"])
    assert not only_letters("Which grade is best?", ["A", "B", "Cs"])
    assert same_number_once(["4.5", "5", "5.0", "4"], 2) == (["4.5", "5", "4"], 1)
    assert same_number_once(["5", "5.0", "x", "4"], 3) == (["5", "x", "4"], 2)
    assert same_number_once(["5", "5.5", "x"], 1) == (["5", "5.5", "x"], 1)


@pytest.mark.parametrize(
    ("prompt", "answer"),
    [
        ("What is the result of 10 mod 3?", 1),
        ("What is (8 + 6) mod 7?", 0),
        ("What is 9 \u00d7 4 mod 6?", 0),
        ("What is 3^4 mod 7?", 4),
        ("What does 9 mod 2 give?", 1),
        ("What is the remainder when 31 is divided by 6?", 1),
        ("What is the middle index of a list from index 0 to index 5?", 2),
        ("What is the middle index of a list with start index 2 and end index 8?", 5),
        ("For a list from index 1 to index 9, what is the middle index?", 5),
        ("If a list starts at index 2 and ends at index 8, what is the middle index?", 5),
        ("In an array with start index 0 and end index 9, what is the middle index?", 4),
        ("What is the slope of the line through the points (1, -2) and (3, 2)?", 2),
        ("If A is (2, 3) and B is (6, 9), what is the slope of the line through them?", 1.5),
    ],
)
def test_D_112_plain_calculations_are_worked_out(prompt: str, answer: float) -> None:
    found = worked_out(prompt)
    assert found is not None and float(found[0]) == answer


@pytest.mark.parametrize(
    "prompt",
    [
        "Which number is congruent to 17 mod 5?",
        "What is 8 + 6 mod 7?",  # two readings
        "What is 5 mod 0?",
        "What is 2^99999 mod 7?",
        "What is not equal to 17 mod 5?",
        "What is the inverse of 3 mod 7?",
        "What is __import__('os') mod 7?",
        "If a list of 9 items is searched twice, what is the middle index?",
        "If a list of 3 items is searched 9 times, what is the middle index?",
        "What is the slope of the line through (2, 3) and (2, 9)?",
        "Why is 17 mod 5 equal to 2?",
        "What is (2 - 7) mod 3?",  # 1 in a textbook, -2 in C
        "If an array starts at index 2 and has 9 elements, what is the middle index?",
        "For a list from index 0 to index 9, rounding up, what is the middle index?",
        "For an array from index -3 to index 5, what is the middle index?",
        "For a list with 5 items and target 9, what is the middle index?",
        "What is the slope of the line through the origin and the midpoint of (2,4) and (4,2)?",
        "Which is NOT true: what is the slope of the line through (0, 0) and (1, 2)?",
        "What is the slope of the line through (0, 0) and (1, 2), as run over rise?",
    ],
)
def test_D_112_anything_else_is_left_alone(prompt: str) -> None:
    assert worked_out(prompt) is None


def test_D_112_the_right_choice_is_found_or_missing() -> None:
    assert right_choice("What is 10 mod 3?", ["2", "1", "0"]) == (1, "10 mod 3 = 1.")
    assert right_choice("What is 3^4 mod 7?", ["1", "2", "3"]) == (None, "3^4 mod 7 = 4.")
    assert right_choice("What is 10 mod 3?", ["2", "one", "0"]) is None
    slope = "What is the slope of the line through (0, 0) and (3, {})?"
    assert right_choice(slope.format(1), ["0.33", "3", "1"]) is None  # a rounded answer
    assert right_choice(slope.format(-6), ["2", "-2", "3"]) == (
        1,
        "The slope is (-6 - 0) / (3 - 0) = -2.",
    )


async def test_D_112_a_wrong_sum_reaches_the_map_corrected() -> None:
    def q(prompt: str, choices: list[str], correct: int) -> dict[str, Any]:
        return {"prompt": prompt, "choices": choices, "correct": correct, "why": "Because."}

    class Sums(FakeLLM):
        async def complete(self, req: Any) -> Any:
            reply = await super().complete(req)
            if req.schema_name != "RubricItems":
                return reply
            items = [
                q("What is 10 mod 3?", ["2", "1", "0"], 0),
                q("What is (8 + 6) mod 7?", ["1", "2", "3"], 1),  # 0 is not offered
                q("What is binary search?", ["A", "B", "C"], 0),
                q("What is 9 mod 3?", ["3", "0", "1", "0.0"], 3),
                q("What does 10 / 2 return in Python 3?", ["5", "5.0", "2"], 1),
            ]
            return ChatReply(json.dumps({"items": items}))

    router = Router(RouterConfig(local=Provider("local", "ollama_chat/test", hosted=False)), Sums())
    result = await compile_aim(Deps(router, HashEmbedder(), ground, FakeKernels()), "Bayes")
    assert result.status == "ready" and result.items
    for got in result.items.values():
        assert [(x["prompt"], x["choices"], x["correct"], x["why"]) for x in got] == [
            ("What is 10 mod 3?", ["2", "1", "0"], 1, "10 mod 3 = 1."),
            ("What is 9 mod 3?", ["3", "0", "1"], 1, "9 mod 3 = 0."),
            ("What does 10 / 2 return in Python 3?", ["5", "5.0", "2"], 1, "Because."),
        ]
