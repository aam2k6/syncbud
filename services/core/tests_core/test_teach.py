"""Plain Teach: a worked example with two predictions (FR-LOOP-3, D-130)."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import pytest
from syncbud_core import teach
from syncbud_core.compiler.kernels import KernelUnavailableError, UnreadableAnswerError
from syncbud_core.learning import Loop, LoopError, node_states
from syncbud_core.store import Concept, InMemoryLearningStore, Lesson
from syncbud_core.testing import FakeKernels

TOTAL = {
    "function_name": "total",
    "signature": "total(xs: list[int]) -> int",
    "description": "sum",
    "reference_impl": "def total(xs):\n    s = 0\n    for x in xs:\n        s += x\n    return s\n",
    "cases": [[[3, 5, 2]], [[1]], [[4, 9]], [[4, 4]], [[9, 1, 7, 2]], [[6, 8]]],
    "property_checks": [],
}

FIB = """def fib(n):
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)
"""


class Kernels(FakeKernels):
    down = False

    async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
        if self.down:
            raise KernelUnavailableError("ConnectError")
        return await super().run(kernel, op, payload)


def make(oracle: str) -> tuple[Loop, InMemoryLearningStore, Kernels, Concept, uuid.UUID]:
    tasks: dict[str, dict[str, Any]] = {
        "math": {"family": "stats.mean"},
        "code": {"spec": TOTAL},
        "one_line": {"spec": TOTAL | {"reference_impl": "def total(xs):\n    return sum(xs)\n"}},
        "rubric": {},
    }
    task = tasks[oracle]
    label = "Mean" if oracle == "math" else "Summing a list"
    kind = "code" if oracle == "one_line" else oracle
    mcq = [{"prompt": "Which?", "choices": ["a", "b"], "correct": 0, "why": "a"}]
    c = Concept(uuid.uuid4(), uuid.uuid4(), "c0", 0, label, "", kind, {"kind": kind, **task}, [], [], mcq)  # fmt: skip
    store, kernels = InMemoryLearningStore(), Kernels()
    store.concept_rows[c.id] = c
    return Loop(store, kernels), store, kernels, c, uuid.uuid4()


def lesson_of(store: InMemoryLearningStore) -> Lesson:
    return max(store.lesson_rows.values(), key=lambda x: x.number)


def answer(lesson: Lesson) -> str:
    k = teach.open_step(lesson)
    assert k is not None
    return str(lesson.payload["steps"][k]["value"])


async def do(loop: Loop, user: uuid.UUID, lesson: Lesson, name: str, text: str = "") -> Any:
    k = teach.open_step(lesson)
    return await loop.act(user, lesson.id, name, text, "root" if k is None else teach.ask_id(k))


@pytest.mark.parametrize("kind", ["math", "code"])
async def test_FR_LOOP_3_two_right_predictions_hand_over(kind: str) -> None:
    loop, store, _, c, user = make(kind)
    view = await loop.start(user, c)
    assert view["stage"] == "TEACH" and not view["teach"]["done"]
    assert node_states([c], await store.states(user, [c.id])) == {"c0": "in_progress"}
    for k in range(2):
        out = await do(loop, user, lesson_of(store), "predict", answer(lesson_of(store)))
        assert out["verdict"]["correct"] and out["verdict"]["explanation"]
        assert out["concept"]["teach"]["done"] is (k == 1)
    assert out["concept"]["teach"] | {"lesson_id": ""} == {
        "lesson_id": "", "done": True, "readiness": 1.0, "ready": True, "more": True,
    }  # fmt: skip
    view = (await do(loop, user, lesson_of(store), "let_me_try"))["concept"]
    assert view["stage"] == "TRANSFER" and view["surface_id"].startswith("item_")
    assert view["progress"]["answered"] == 0 and not store.evidence_rows  # no marks for these


@pytest.mark.parametrize(
    ("what", "ready"),
    [
        (["right", "right"], True),
        (["right", "wrong"], True),
        (["right", "show"], False),
        (["wrong", "wrong"], False),
        (["show", "show"], False),
    ],
)
async def test_FR_LOOP_3_readiness(what: list[str], ready: bool) -> None:
    loop, store, _, c, user = make("math")
    await loop.start(user, c)
    for w in what:
        les = lesson_of(store)
        if w == "show":
            out = await do(loop, user, les, "show_me")
        else:
            out = await do(loop, user, les, "predict", answer(les) if w == "right" else "-999")
    assert out["concept"]["teach"]["ready"] is ready


@pytest.mark.parametrize("kind", ["math", "code"])
async def test_FR_LOOP_3_nothing_to_come_is_sent(kind: str) -> None:
    """Neither the answer of the open prediction nor any later step leaves the server."""
    loop, store, _, c, user = make(kind)
    view = await loop.start(user, c)
    for _ in range(2):
        les = lesson_of(store)
        here = teach.open_step(les)
        assert here is not None
        wire = json.dumps(view, ensure_ascii=False)
        steps = les.payload["steps"]
        for text in [
            steps[here]["why"],
            *[s[k] for s in steps[here + 1 :] for k in ("say", "ask", "why")],
        ]:
            assert text is None or json.dumps(text, ensure_ascii=False)[1:-1] not in wire
        for word in ("upto", "gives", "trace_args", '"value": null', "shows", "raised"):
            assert f'"{word}"' not in wire
        parts = view["a2ui"][1]["updateComponents"]["components"]
        checks = [p for p in parts if p["component"] == "PredictionCheck"]
        assert checks[-1]["feedback"] is None
        assert parts[0]["more"] == len(steps) - here - 1
        if kind == "code":
            (stepper,) = [p for p in parts if p["component"] == "TraceStepper"]
            assert len(stepper["steps"]) == steps[here]["upto"] + 1
        view = (await do(loop, user, les, "show_me"))["concept"]


async def test_FR_LOOP_3_a_call_about_to_return_does_not_show_its_value() -> None:
    les = Lesson(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), 1, "code", {
        "item": {"prompt": "Follow f(2).", "code": "def f(n): ...", "params": {"trace": [
            {"event": "call", "line": 1, "vars": []},
            {"event": "return", "line": 1, "vars": [], "gives": "777"}]}},
        "steps": [{"say": "s", "ask": "?", "answer_kind": "json", "value": "777", "why": "w", "upto": 1}],
    })  # fmt: skip
    assert "777" not in json.dumps(teach.render(les))
    les.results.append({"correct": True, "shown": False, "at": ""})
    assert "gives back 777" in json.dumps(teach.render(les))


async def test_D_130_a_prediction_is_taken_once() -> None:
    loop, store, _, c, user = make("math")
    await loop.start(user, c)
    les = lesson_of(store)
    first = teach.ask_id(teach.open_step(les) or 0)
    a, b = await asyncio.gather(
        loop.act(user, les.id, "predict", "-999", first),
        loop.act(user, les.id, "predict", "-998", first),
    )
    assert [a["verdict"], b["verdict"]].count(None) == 1
    assert len(lesson_of(store).results) == 1
    for name in ("predict", "show_me"):  # sent again, or from a tab left open at the first step
        late = await loop.act(user, les.id, name, "-999", first)
        assert late["verdict"] is None and not late["concept"]["teach"]["done"]
    assert len(lesson_of(store).results) == 1
    assert not await store.add_result(les.id, 0, {"correct": True, "shown": False, "at": ""})


async def test_D_130_two_tabs_make_one_example() -> None:
    loop, store, _, c, user = make("math")
    a, b = await asyncio.gather(loop.start(user, c), loop.start(user, c))
    assert len(store.lesson_rows) == 1 and a["teach"] == b["teach"]


async def test_D_130_an_outage_saves_nothing_and_can_be_tried_again() -> None:
    loop, store, kernels, c, user = make("math")
    kernels.down = True
    with pytest.raises(KernelUnavailableError):
        await loop.start(user, c)
    assert not store.state_rows and not store.lesson_rows
    kernels.down = False
    assert (await loop.start(user, c))["stage"] == "TEACH"
    kernels.down = True
    with pytest.raises(KernelUnavailableError):
        await do(loop, user, lesson_of(store), "predict", "3")
    assert not lesson_of(store).results
    with pytest.raises(KernelUnavailableError):  # no question could be made: still usable later
        await do(loop, user, lesson_of(store), "let_me_try")
    kernels.down = False
    assert (await loop.start(user, c))["surface_id"].startswith("item_")


async def test_D_130_an_unreadable_prediction_is_asked_again() -> None:
    loop, store, _, c, user = make("math")
    await loop.start(user, c)
    with pytest.raises(UnreadableAnswerError):
        await do(loop, user, lesson_of(store), "predict", "three")
    assert not lesson_of(store).results


@pytest.mark.parametrize("kind", ["rubric", "one_line"])
async def test_D_130_without_an_example_the_questions_come_first(kind: str) -> None:
    loop, store, _, c, user = make(kind)
    view = await loop.start(user, c)
    assert view["stage"] == "TRANSFER" and view["teach"] is None and not store.lesson_rows
    assert view["surface_id"].startswith("item_")


async def test_D_130_another_example_has_other_numbers_and_ends_at_two() -> None:
    loop, store, _, c, user = make("math")
    await loop.start(user, c)
    first = lesson_of(store)
    early = (await do(loop, user, first, "another_example"))["concept"]
    assert early["teach"]["lesson_id"] == str(first.id)  # not before this one is finished
    for _ in range(2):
        await do(loop, user, first, "show_me")
        first = lesson_of(store)
    view = (await do(loop, user, first, "another_example"))["concept"]
    second = lesson_of(store)
    assert view["teach"]["lesson_id"] == str(second.id) != str(first.id)
    assert second.payload["item"]["params"] != first.payload["item"]["params"]
    for _ in range(2):
        view = (await do(loop, user, second, "show_me"))["concept"]
        second = lesson_of(store)
    assert view["teach"]["more"] is False
    await do(loop, user, second, "another_example")
    assert len(store.lesson_rows) == 2


@pytest.mark.parametrize("kind", ["math", "code"])
async def test_FR_LOOP_8_questions_do_not_repeat_the_example(kind: str) -> None:
    loop, store, _, c, user = make(kind)
    await loop.start(user, c)
    les = lesson_of(store)
    view = (await do(loop, user, les, "let_me_try"))["concept"]
    surfaces, seen = [], []
    for _ in range(4):
        item = await store.get_item(uuid.UUID(view["surface_id"].removeprefix("item_")))
        assert item is not None
        surfaces.append(item.payload["surface"])
        seen.append(item.payload["params"].get("args") or item.payload["params"])
        view = (await loop.act(user, item.id, "submit_answer", "0"))["concept"]
    params = les.payload["item"]["params"]
    shown = params["shows"] + [params["args"]] if kind == "code" else [params]
    assert not [x for x in seen if x in shown] and len({json.dumps(x) for x in seen}) == 4
    if kind == "math":
        assert surfaces[0] != les.payload["item"]["surface"]


async def test_D_130_the_example_can_be_opened_again_from_the_questions() -> None:
    loop, store, _, c, user = make("math")
    await loop.start(user, c)
    les = lesson_of(store)
    view = (await do(loop, user, les, "let_me_try"))["concept"]
    question = view["surface_id"]
    view = (await do(loop, user, les, "open_example"))["concept"]
    assert view["stage"] == "TEACH" and view["teach"]["lesson_id"] == str(les.id)
    view = (await do(loop, user, les, "let_me_try"))["concept"]
    assert view["surface_id"] == question  # the open question waited


async def test_D_130_a_lesson_belongs_to_its_learner() -> None:
    loop, store, _, c, user = make("math")
    await loop.start(user, c)
    with pytest.raises(LoopError):
        await do(loop, uuid.uuid4(), lesson_of(store), "show_me")


async def test_FR_LOOP_1_every_change_of_stage_is_logged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from syncbud_core import learning

    moves: list[str] = []
    monkeypatch.setattr(
        learning.log, "info", lambda e, **k: moves.append(k["to"]) if e == "loop.stage" else None
    )
    loop, store, _, c, user = make("math")
    await loop.start(user, c)
    les = lesson_of(store)
    await do(loop, user, les, "let_me_try")
    await do(loop, user, les, "let_me_try")  # a second tap changes nothing
    for _ in range(4):
        item = await store.open_item(user, c.id)
        assert item is not None
        right = (await loop.kernels.run("math", "solve", {"item": item.payload}))["expected"]
        await loop.act(user, item.id, "submit_answer", right)
    assert moves == ["TEACH", "TRANSFER", "UNDERSTOOD"]


async def test_D_130_another_example_is_offered_only_when_there_is_one() -> None:
    loop, store, _, c, user = make("code")
    c.kernel_task["spec"] = TOTAL | {  # every run goes through the smaller calls: one example only
        "function_name": "fib", "reference_impl": FIB, "cases": [[0], [1], [4], [6], [7], [9]],
    }  # fmt: skip
    await loop.start(user, c)
    first = lesson_of(store)
    for _ in range(2):
        view = (await do(loop, user, first, "show_me"))["concept"]
        first = lesson_of(store)
    assert view["teach"]["done"] and view["teach"]["more"] is False


async def test_D_130_when_no_example_is_left_the_learner_stays() -> None:
    loop, store, _, c, user = make("code")
    await loop.start(user, c)
    first = lesson_of(store)
    for _ in range(2):
        view = (await do(loop, user, first, "show_me"))["concept"]
        first = lesson_of(store)
    assert view["teach"]["more"] is True
    store.asked_params = lambda *_: _all(TOTAL["cases"])  # type: ignore[method-assign]
    view = (await do(loop, user, first, "another_example"))["concept"]
    assert view["stage"] == "TEACH" and view["teach"]["lesson_id"] == str(first.id)


async def _all(cases: Any) -> list[dict[str, Any]]:
    return [{"args": a} for a in cases]


async def test_D_130_a_second_example_never_shows_an_open_question() -> None:
    """Recursion: the run for 6 makes the call for 4, which may be the question on the table."""
    loop, store, _, c, user = make("code")
    c.kernel_task["spec"] = TOTAL | {
        "function_name": "fib", "reference_impl": FIB, "cases": [[k] for k in range(9)],
    }  # fmt: skip
    store.asked_params = lambda *_: _all([[3]])  # type: ignore[method-assign]
    for n in range(1, 12):
        made = await loop._example(user, c, n)
        if made is not None:
            calls = [e for e in made["item"]["params"]["trace"] if e["event"] == "call"]
            assert {"name": "n", "value": "3"} not in [e["vars"][0] for e in calls]


async def test_D_130_maths_examples_avoid_every_number_already_used() -> None:
    from syncbud_kernels import walks

    had: list[dict[str, Any]] = []
    for _ in range(6):
        had.append(walks.walk("stats.mean", 7, had)["item"]["params"])
    assert len({json.dumps(p) for p in had}) == 6
