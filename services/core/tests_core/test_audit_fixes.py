"""D-102: defects found by the whole-project audit of 2026-12-28, each with the case that failed."""

from __future__ import annotations

import io
import json
import uuid
from typing import Any

import httpx
import pytest
import structlog
from syncbud_core.compiler.kernels import (
    HttpKernelClient,
    KernelCallError,
    KernelUnavailableError,
    UnreadableAnswerError,
)
from syncbud_core.compiler.pipeline import Deps, compile_aim, fill_concepts
from syncbud_core.learning import PLACEHOLDER, Loop, LoopError
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.retrieval import documents
from syncbud_core.retrieval.embed import HashEmbedder
from syncbud_core.store import Concept, InMemoryLearningStore, Item
from syncbud_core.testing import FakeKernels, FakeLLM, ground, start_questions
from syncbud_kernels.answers import rational_matches

SPEC: dict[str, Any] = {
    "function_name": "double",
    "signature": "double(x: int) -> int",
    "description": "twice x",
    "reference_impl": "def double(x):\n    return x * 2\n",
    "cases": [[1], [2], [3], [4], [5]],
    "property_checks": [],
}


class Kernels(FakeKernels):
    down = False

    async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
        if self.down:
            raise KernelUnavailableError("ConnectError")
        return await super().run(kernel, op, payload)


# D-108: a maths exercise is asked only when the concept's name is its topic
NAMES = {"prob.combinations": "Combinations", "prob.bayes": "Bayes' Theorem"}


def concept(oracle: str, task: dict[str, Any], mcq: list[dict[str, Any]] | None = None) -> Concept:
    label = NAMES.get(str(task.get("family")), "Idea")
    return Concept(
        uuid.uuid4(), uuid.uuid4(), "c0", 0, label, "", oracle, {"kind": oracle, **task}, [], [], mcq or []
    )  # fmt: skip


def loop_with(c: Concept) -> tuple[Loop, InMemoryLearningStore, Kernels]:
    store, kernels = InMemoryLearningStore(), Kernels()
    store.concept_rows[c.id] = c
    return Loop(store, kernels), store, kernels


def open_id(view: dict[str, Any]) -> uuid.UUID:
    return uuid.UUID(view["surface_id"].removeprefix("item_"))


# ---- ADR-008: the background fill keeps notes local ----------------------------------------


@pytest.mark.parametrize(
    ("uploads", "consent", "hosted"),
    [(["u1"], False, False), (["u1"], True, True), ([], False, True)],
)
async def test_ADR_008_fill_follows_the_notes_consent(
    uploads: list[str], consent: bool, hosted: bool
) -> None:
    seen: list[str] = []

    class Spy(FakeLLM):
        async def complete(self, req: Any) -> Any:
            seen.append(req.model)
            return await super().complete(req)

    router = Router(
        RouterConfig(
            hosted=(Provider("groq", "groq/x", hosted=True),),
            local=Provider("local", "ollama_chat/t", hosted=False),
        ),
        Spy(),
    )
    d = Deps(router, HashEmbedder(), ground, FakeKernels(), notes_to_hosted=consent)
    res = await compile_aim(d, "Understand Bayes' theorem", uploads)
    assert res.graph is not None
    seen.clear()
    await fill_concepts(d, "Understand Bayes", res.graph, ["c0", "c1"], upload_ids=uploads)
    assert seen and any(m.startswith("groq") for m in seen) is hosted


# ---- the kernel runner is down ---------------------------------------------------------------


async def test_a_runner_that_is_down_is_a_kernel_error() -> None:
    def refuse(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    for handler in (refuse, lambda _: httpx.Response(500)):
        client = HttpKernelClient("http://kernels", httpx.MockTransport(handler))
        with pytest.raises(KernelUnavailableError):
            await client.run("math", "generate", {})
    client = HttpKernelClient(
        "http://kernels", httpx.MockTransport(lambda _: httpx.Response(422, json={"detail": "no"}))
    )
    with pytest.raises(KernelCallError) as exc:
        await client.run("math", "generate", {})
    assert not isinstance(exc.value, KernelUnavailableError)
    reply = httpx.Response(400, json={"detail": "Type a whole number."})
    client = HttpKernelClient("http://kernels", httpx.MockTransport(lambda _: reply))
    with pytest.raises(UnreadableAnswerError, match="Type a whole number"):
        await client.run("math", "check", {})


async def test_an_outage_never_uses_up_the_answer() -> None:
    c = concept("math", {"family": "prob.bayes"})
    loop, _, kernels = loop_with(c)
    user = uuid.uuid4()
    item = open_id(await start_questions(loop, user, c))
    kernels.down = True
    with pytest.raises(KernelUnavailableError):
        await loop.act(user, item, "submit_answer", "1/2")
    kernels.down = False
    out = await loop.act(user, item, "submit_answer", "1/2")
    assert "already" not in out["verdict"]["explanation"]
    assert out["concept"]["progress"]["answered"] == 1
    again = await loop.act(user, item, "submit_answer", "1/2")
    assert "already" in again["verdict"]["explanation"]
    assert again["concept"]["progress"]["answered"] == 1


async def test_an_outage_while_making_a_question_leaves_nothing_behind() -> None:
    c = concept("math", {"family": "prob.bayes"})
    loop, store, kernels = loop_with(c)
    user = uuid.uuid4()
    kernels.down = True
    with pytest.raises(KernelUnavailableError):
        await start_questions(loop, user, c)
    assert not store.items
    kernels.down = False
    assert (await start_questions(loop, user, c))["surface_id"].startswith("item_")


async def test_a_concept_without_questions_stores_no_empty_item() -> None:
    c = concept("rubric", {"rubric": ["x"]})
    loop, store, _ = loop_with(c)
    user = uuid.uuid4()
    empty = Item(uuid.uuid4(), user, c.id, "rubric", 1, 0, {"mcq": None})
    await store.add_item(empty)  # as stored before the fix
    view = await start_questions(loop, user, c)
    assert "No check question" in json.dumps(view["a2ui"])
    assert list(store.items) == [empty.id]
    c.mcq.append({"prompt": "Q?", "choices": ["a", "b"], "correct": 0, "why": "w"})
    assert open_id(await loop.view(user, c)) != empty.id  # the empty one no longer blocks it


async def test_an_empty_item_is_not_created() -> None:
    c = concept("rubric", {"rubric": ["x"]})
    loop, store, _ = loop_with(c)
    await start_questions(loop, uuid.uuid4(), c)
    assert not store.items


async def test_code_concepts_wait_while_the_runner_is_down() -> None:
    kernels = Kernels()
    kernels.down = True
    router = Router(RouterConfig(local=Provider("local", "ollama_chat/t", hosted=False)), FakeLLM())
    res = await compile_aim(Deps(router, HashEmbedder(), ground, kernels), "Understand Bayes")
    assert res.graph is not None and res.status == "partial"  # and so never cached
    kinds = {c["node_id"]: c["kernel_task"]["kind"] for c in res.graph["concepts"]}
    assert "math" in kinds.values() and res.key_vector is None  # maths lost only its trial run
    assert res.preparing and not set(res.items) & set(res.preparing)
    d = Deps(router, HashEmbedder(), ground, kernels)
    again = await fill_concepts(d, "x", res.graph, res.preparing, upload_ids=[])
    assert again.missing == res.preparing and not again.concepts and not again.items
    kernels.down = False
    done = await fill_concepts(d, "x", res.graph, res.preparing, upload_ids=[])
    assert not done.missing
    assert {c["kernel_task"]["kind"] for c in done.concepts.values()} == {"code"}


# ---- FR-LOOP-8: no question comes back with its answer already shown -------------------------


async def test_FR_LOOP_8_code_inputs_do_not_repeat_in_a_round() -> None:
    for _ in range(12):
        c = concept("code", {"spec": SPEC})
        loop, store, _ = loop_with(c)
        user = uuid.uuid4()
        view = await start_questions(loop, user, c)
        for _ in range(4):
            view = (await loop.act(user, open_id(view), "submit_answer", "0"))["concept"]
        items = sorted(store.items.values(), key=lambda i: i.created_at)
        params = [i.payload["params"] for i in items]
        assert len({json.dumps(p["args"]) for p in params}) == 5
        traced = [(k, p["trace_args"]) for k, p in enumerate(params) if p["trace"]]
        assert traced and all(shown == params[k - 1]["args"] for k, shown in traced)


async def test_FR_LOOP_8_maths_numbers_do_not_repeat_in_a_round() -> None:
    for _ in range(60):  # combinations repeated in 1 round of 5 before
        c = concept("math", {"family": "prob.combinations"})
        loop, store, _ = loop_with(c)
        user = uuid.uuid4()
        view = await start_questions(loop, user, c)
        for _ in range(3):
            view = (await loop.act(user, open_id(view), "submit_answer", "0"))["concept"]
        assert len({json.dumps(i.payload["params"]) for i in store.items.values()}) == 4


@pytest.mark.parametrize("name", ["submit_answer", "skip"])
async def test_an_outage_after_the_answer_still_shows_its_result(name: str) -> None:
    class NoNext(Kernels):
        async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
            if op == "generate" and self.down:
                raise KernelUnavailableError("ConnectError")
            return await FakeKernels.run(self, kernel, op, payload)

    c = concept("math", {"family": "prob.bayes"})
    store, kernels = InMemoryLearningStore(), NoNext()
    store.concept_rows[c.id] = c
    loop, user = Loop(store, kernels), uuid.uuid4()
    item = open_id(await start_questions(loop, user, c))
    kernels.down = True
    out = await loop.act(user, item, name, "1/2")
    shown = json.dumps(out["concept"]["a2ui"])
    assert "next question is not ready" in shown and out["verdict"]["explanation"] in shown
    again = await loop.act(user, item, name, "1/2")  # sent twice: no error either
    assert "already" in again["verdict"]["explanation"]
    with pytest.raises(KernelUnavailableError):  # opening the page says "try again"
        await start_questions(loop, user, c)
    kernels.down = False
    assert (await start_questions(loop, user, c))["surface_id"].startswith("item_")


@pytest.mark.parametrize("text", ["abc", "three", "1/0", ""])
async def test_D_103_an_unreadable_answer_is_asked_again(text: str) -> None:
    c = concept("math", {"family": "prob.bayes"})
    loop, store, _ = loop_with(c)
    user = uuid.uuid4()
    item = open_id(await start_questions(loop, user, c))
    with pytest.raises(UnreadableAnswerError):
        await loop.act(user, item, "submit_answer", text)
    assert store.items[item].answered_at is None and len(store.items) == 1
    out = await loop.act(user, item, "submit_answer", "1/2")
    assert out["concept"]["progress"]["answered"] == 1


async def test_an_old_empty_item_cannot_be_answered() -> None:
    c = concept("rubric", {"rubric": ["x"]})
    loop, store, _ = loop_with(c)
    user = uuid.uuid4()
    empty = Item(uuid.uuid4(), user, c.id, "rubric", 1, 0, {"mcq": None})
    await store.add_item(empty)
    with pytest.raises(LoopError):
        await loop.act(user, empty.id, "submit_answer", "o0")


def test_the_answer_hint_would_itself_be_accepted() -> None:
    from fractions import Fraction

    fraction, decimal = PLACEHOLDER["rational"].removeprefix("for example ").split(" or ")
    assert rational_matches(Fraction(fraction), decimal)


# ---- FR-AIM-1: odd files -----------------------------------------------------------------------


def test_FR_AIM_1_nul_characters_never_reach_the_database() -> None:
    late = b"# T\n" + b"x " * 5000 + b"\x00 tail"
    doc = documents.parse_upload("a.md", late)
    assert "\x00" not in doc.sections[0].text and "tail" in doc.sections[0].text


def test_FR_AIM_1_any_parser_crash_is_a_clear_message(monkeypatch: pytest.MonkeyPatch) -> None:
    from pypdf import PdfWriter
    from pypdf.errors import LimitReachedError

    w = PdfWriter()
    w.add_blank_page(100, 100)
    buf = io.BytesIO()
    w.write(buf)

    odd = "a\x00b\ud800c"
    monkeypatch.setattr("pypdf._page.PageObject.extract_text", lambda *_, **__: odd)
    assert documents.parse_upload("a.pdf", buf.getvalue()).sections[0].text == "abc"
    item = type("Outline", (), {"title": odd})()
    assert documents._outline_titles([item]) == ["abc"]

    def bad(*_: Any, **__: Any) -> str:
        raise LimitReachedError("too many")

    monkeypatch.setattr("pypdf._page.PageObject.extract_text", bad)
    with (
        structlog.testing.capture_logs() as logs,
        pytest.raises(documents.UploadError, match="could not be read"),
    ):
        documents.parse_upload("a.pdf", buf.getvalue())
    assert [(e["event"], e["error"]) for e in logs] == [
        ("upload.pdf_unreadable", "LimitReachedError")
    ]


async def test_D_105_two_taps_at_once_leave_one_open_question() -> None:
    import asyncio

    c = concept("math", {"family": "prob.bayes"})
    loop, store, kernels = loop_with(c)
    real = kernels.run

    async def slow(*a: Any) -> Any:
        await asyncio.sleep(0.01)  # both requests see "no open question" before either saves
        return await real(*a)

    kernels.run = slow  # type: ignore[assignment,method-assign]
    user = uuid.uuid4()
    a, b = await asyncio.gather(start_questions(loop, user, c), start_questions(loop, user, c))
    assert open_id(a) == open_id(b) and len(store.items) == 1


async def test_D_105_a_slow_tap_never_brings_back_an_answered_question() -> None:
    c = concept("math", {"family": "prob.bayes"})
    loop, store, kernels = loop_with(c)
    user = uuid.uuid4()
    real, other = kernels.run, Loop(store, FakeKernels())
    first: list[uuid.UUID] = []

    async def slow(*a: Any) -> Any:
        payload = await real(*a)
        if not first:  # meanwhile, in another tab: the same question is made and answered
            made = await other._new_item(user, c)
            assert made is not None
            first.append(made.id)
            await store.answer_item(made.id)
        return payload

    kernels.run = slow  # type: ignore[assignment,method-assign]
    view = await start_questions(loop, user, c)
    assert open_id(view) != first[0] and len(store.items) == 2
    a, b = store.items.values()
    assert a.payload["params"] != b.payload["params"] and a.seed != b.seed
