"""D-104: check questions get a second look by a model that does not see the marked answer."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from syncbud_core.compiler import quiz_check
from syncbud_core.compiler.pipeline import Deps, compile_aim
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.llm.transport import ChatReply
from syncbud_core.retrieval.embed import HashEmbedder
from syncbud_core.store import InMemoryLearningStore
from syncbud_core.testing import FakeKernels, FakeLLM, ground
from syncbud_schemas.compiler.QuizReview import QuizReview

RIGHT = {
    "Q0?": ["b"],
    "Q1?": ["b"],
    "Q2?": ["a", "b"],
    "Q3?": [],
    "Q4?": ["b"],
    "Q5?": ["b"],
    "Q6?": ["b"],
}
QS = [{"prompt": p, "choices": ["a", "b", "c"], "correct": 1, "why": "SECRET"} for p in RIGHT]
QS[4]["correct"] = 0  # marked wrong


FAIR = ["Q0?", "Q1?", "Q5?", "Q6?"]


def judged(messages: list[dict[str, str]], skip: int = 0) -> dict[str, Any]:
    """A perfect reviewer: reads the prompt as shown and answers from RIGHT."""
    text = messages[-1]["content"]
    assert "SECRET" not in str(messages)
    out = []
    for m in re.finditer(r"Question (\d+): (.*)\n((?:\d+\. .*\n?)+)", text):
        rows = re.findall(r"(\d+)\. (.*)", m[3])
        right = [int(n) for n, c in rows if c in RIGHT.get(m[2], ["b"])]
        out.append({"question": int(m[1]), "reason": "", "correct": right})
    return {"answers": out[skip:]}


@pytest.mark.parametrize("batch", [1, 2, 4, 7])
async def test_D_104_only_questions_with_one_right_marked_choice_stay(batch: int) -> None:
    async def ask(messages: list[dict[str, str]]) -> Any:
        return QuizReview.model_validate(judged(messages))

    assert [q["prompt"] for q in await quiz_check.fair(QS, ask, batch)] == FAIR


async def test_D_104_a_question_the_reviewer_skipped_was_not_checked() -> None:
    async def ask(messages: list[dict[str, str]]) -> Any:
        return QuizReview.model_validate(judged(messages, skip=1))

    assert await quiz_check.called_right(QS[:2], ask) == [None, {1}]
    assert [q["prompt"] for q in await quiz_check.fair(QS[:2], ask)] == ["Q1?"]


class Model(FakeLLM):
    def __init__(self, fail: str = "") -> None:
        super().__init__()
        self.seen: list[str] = []
        self.fail = fail
        self.batches: list[list[str]] = []
        self.leave_out = 0

    async def complete(self, req: Any) -> Any:
        self.seen.append(f"{req.schema_name}:{req.model}")
        if req.schema_name == self.fail and "hosted" in req.model:
            raise RuntimeError("hosted is down")
        if req.schema_name == "RubricItemsLong":
            return ChatReply(json.dumps({"items": QS}))
        if req.schema_name == "RubricItemsBatch":
            heads = re.findall(r"## Concept (\d+): (.*)", req.messages[-1]["content"])
            self.batches.append([label for _, label in heads])
            out = [{"concept": int(n), "items": QS} for n, _ in heads]
            return ChatReply(json.dumps({"concepts": out[self.leave_out :]}))
        if req.schema_name == "QuizReview":
            return ChatReply(json.dumps(judged(req.messages)))
        return await super().complete(req)


async def compiled(
    model: Model, *, on: bool = True, hosted: bool = True, batch: int = 1
) -> list[list[str]]:
    local = Provider("local", "ollama_chat/test", hosted=False)
    chain = (Provider("h", "hosted/test", hosted=True),) if hosted else ()
    router = Router(RouterConfig(local=local, hosted=chain), model)
    store = InMemoryLearningStore()
    deps = Deps(router, HashEmbedder(), ground, FakeKernels(), store, quota_wait_s=0)
    deps.quiz_check, deps.quiz_batch = on, batch
    res = await compile_aim(deps, "Understand Bayes' theorem")
    assert res.status == "ready" and res.items
    return [[q["prompt"] for q in qs] for qs in res.items.values()]


async def test_D_104_the_compile_keeps_only_checked_questions() -> None:
    model = Model()
    maps = await compiled(model)
    assert all(qs == FAIR for qs in maps)
    # one check per concept: with several, a failed one would let rejected questions through
    assert sum(s.startswith("QuizReview") for s in model.seen) == len(maps)
    assert not any(s.startswith("RubricItems:") for s in model.seen)


@pytest.mark.parametrize(("on", "hosted"), [(False, True), (True, False)])
async def test_D_104_off_or_without_a_hosted_model_nothing_changes(on: bool, hosted: bool) -> None:
    model = Model()
    assert all(len(qs) == 3 for qs in await compiled(model, on=on, hosted=hosted))
    assert not any(s.startswith(("RubricItemsLong", "QuizReview")) for s in model.seen)


async def test_D_104_a_failed_check_keeps_the_questions_and_never_uses_the_local_model() -> None:
    model = Model(fail="QuizReview")
    assert all(len(qs) == 7 for qs in await compiled(model))
    assert not any(s == "QuizReview:ollama_chat/test" for s in model.seen)
    model = Model(fail="RubricItemsLong")
    # the short list is written instead, and still checked (its Q0 and Q2 are marked wrong)
    assert all(qs == ["Q1?"] for qs in await compiled(model))
    assert not any(s == "RubricItemsLong:ollama_chat/test" for s in model.seen)


def calls(model: Model, schema: str) -> int:
    return sum(s.startswith(schema + ":") for s in model.seen)


async def test_D_106_three_concepts_share_one_call() -> None:
    model = Model()
    maps = await compiled(model, batch=3)
    assert all(qs == FAIR for qs in maps)  # still checked, one call per concept
    assert calls(model, "QuizReview") == len(maps) > 1
    assert calls(model, "RubricItemsBatch") == -(-len(maps) // 3) - (len(maps) % 3 == 1)
    assert calls(model, "RubricItemsLong") == (len(maps) % 3 == 1)  # one left: a single call
    assert calls(model, "RubricItems") == 0
    labels = [x for b in model.batches for x in b]
    assert len(labels) == len(set(labels)) == len(maps) - (len(maps) % 3 == 1)


async def test_D_106_a_concept_left_out_is_written_on_its_own() -> None:
    model = Model()
    model.leave_out = 1
    maps = await compiled(model, batch=3)
    assert all(qs == FAIR for qs in maps)
    batches = calls(model, "RubricItemsBatch")
    assert calls(model, "RubricItemsLong") == batches + (len(maps) % 3 == 1) > 0


async def test_D_106_a_failed_batch_or_no_hosted_model_falls_back_to_single_calls() -> None:
    model = Model(fail="RubricItemsBatch")
    assert all(len(qs) == 3 for qs in await compiled(model, on=False, batch=3))
    assert "RubricItemsBatch:ollama_chat/test" not in model.seen
    model = Model()
    assert all(len(qs) == 3 for qs in await compiled(model, hosted=False, batch=3))
    assert calls(model, "RubricItemsBatch") == 0
