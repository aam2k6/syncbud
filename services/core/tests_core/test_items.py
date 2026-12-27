"""D-094: check questions with two right choices, from Akul's Ramayana test (2026-12-27)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from syncbud_core.compiler.items import also_right
from syncbud_core.compiler.pipeline import Deps, compile_aim
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.llm.transport import ChatReply
from syncbud_core.retrieval.embed import HashEmbedder
from syncbud_core.store import InMemoryLearningStore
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
