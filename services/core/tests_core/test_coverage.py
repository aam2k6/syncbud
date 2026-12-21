"""ADR-002 option 3 / D-023: retrieval-anchored coverage check."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

from syncbud_core.compiler.coverage import MAX_TOPICS, candidate_topics, cover_topics
from syncbud_core.compiler.pipeline import Deps, compile_aim
from syncbud_core.compiler.skeleton import Skeleton
from syncbud_core.llm import LLMError, Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.retrieval.embed import HashEmbedder
from syncbud_core.testing import FakeKernels, FakeLLM, ground

SK = Skeleton(
    [
        ("Conditional probability", "The probability of A given B."),
        ("Prior probability", "Belief before evidence."),
        ("Likelihood", "Probability of the evidence given the hypothesis."),
        ("Posterior probability", "Belief after evidence."),
        ("Bayes' formula", "Posterior is likelihood times prior over evidence."),
    ],
    [],
    [(0, 4), (1, 4), (2, 4), (4, 3)],
)


def reply(*adds: tuple[int, str]) -> Any:
    return SimpleNamespace(
        additions=[SimpleNamespace(topic=t, label=lab, summary="s") for t, lab in adds]
    )


def test_D_023_candidate_topics_drop_generic_and_duplicate_headings() -> None:
    got = candidate_topics(
        ["History", "Base rate", "base rate", "1.2 Base rate fallacy", "Bayes' theorem", "x"],
        "Bayes' theorem",
    )
    assert got == ["Base rate", "Base rate fallacy"]
    assert len(candidate_topics([f"Topic {i}" for i in range(99)], "aim")) == MAX_TOPICS


async def test_D_023_adds_picked_topics_after_their_nearest_concept() -> None:
    seen: list[list[str]] = []

    async def ask(concepts: list[str], topics: list[str]) -> Any:
        seen.append(topics)
        return reply((0, "Base rate"), (99, "Out of range"))

    sk = await cover_topics(SK, ["History", "Base rate"], "Bayes' theorem", HashEmbedder(), ask)
    assert seen == [["Base rate"]]
    assert [c[0] for c in sk.concepts][-1] == "Base rate" and len(sk.concepts) == 6
    assert any(b == 5 for _, b in sk.prereqs)  # wired into the DAG
    assert sk.notes and "Base rate" in sk.notes[-1]


async def test_D_023_no_call_when_every_topic_is_covered_or_generic() -> None:
    async def ask(concepts: list[str], topics: list[str]) -> Any:
        raise AssertionError("no call expected")

    lines = [f"{label}. {summary}" for label, summary in SK.concepts]
    out = await cover_topics(SK, ["History", *lines], "Bayes", HashEmbedder(), ask)
    assert out is SK
    assert await cover_topics(SK, [], "Bayes", HashEmbedder(), ask) is SK


async def test_D_023_duplicates_of_existing_concepts_are_not_added() -> None:
    async def ask(concepts: list[str], topics: list[str]) -> Any:
        return SimpleNamespace(
            additions=[SimpleNamespace(topic=0, label=SK.concepts[1][0], summary=SK.concepts[1][1])]
        )

    out = await cover_topics(SK, ["Base rate"], "Bayes", HashEmbedder(), ask)
    assert len(out.concepts) == len(SK.concepts)


async def topic_ground(aim: str, upload_ids: Any) -> Any:
    return replace(await ground(aim, upload_ids), topics=["History", "Normalising constant"])


def deps(llm: Any) -> Deps:
    router = Router(RouterConfig(local=Provider("local", "m", hosted=False)), llm)
    return Deps(router, HashEmbedder(), topic_ground, FakeKernels(), None)


async def test_D_023_compile_adds_a_source_concept() -> None:
    llm = FakeLLM()
    res = await compile_aim(deps(llm), "Understand Bayes' theorem")
    assert res.status == "ready" and res.graph is not None
    assert "CoverageAdditions" in llm.calls
    labels = [n["label"] for n in res.graph["nodes"]]
    assert "Base rate" in labels


async def test_D_023_coverage_failure_keeps_the_map() -> None:
    class Failing(FakeLLM):
        async def complete(self, req: Any) -> Any:
            if req.schema_name == "CoverageAdditions":
                raise LLMError("down")
            return await super().complete(req)

    res = await compile_aim(deps(Failing()), "Understand Bayes' theorem")
    assert res.status == "ready"
