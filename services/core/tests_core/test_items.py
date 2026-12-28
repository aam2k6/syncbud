"""D-094: check questions with two right choices, from Akul's Ramayana test (2026-12-27)."""

from __future__ import annotations

import json
import uuid
from collections import Counter
from typing import Any

import pytest
from syncbud_core.compiler.items import also_right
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


async def test_D_100_the_learner_gets_the_shuffled_order_and_is_checked_against_it() -> None:
    store = InMemoryLearningStore()
    user, places = uuid.uuid4(), Counter[int]()
    for _ in range(40):
        mcq = [{**MCQ, "correct": 0, "why": "He does."}]
        c = Concept(uuid.uuid4(), uuid.uuid4(), "c0", 0, "Sita", "", "rubric", {}, [], [], mcq)
        item = await Loop(store, FakeKernels())._new_item(user, c)
        q = item.payload["mcq"]
        assert q["choices"][q["correct"]] == "Ravana"
        places[q["correct"]] += 1
    assert len(places) == 4
