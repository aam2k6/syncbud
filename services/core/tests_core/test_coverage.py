"""ADR-002 option 3 / D-023: retrieval-anchored coverage check."""

from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

from syncbud_core.compiler.consensus import same_idea
from syncbud_core.compiler.coverage import (
    MAX_TOPICS,
    candidate_topics,
    cover_topics,
    recover_drafted,
)
from syncbud_core.compiler.pipeline import Deps, compile_aim
from syncbud_core.compiler.skeleton import MAP_CAP, Skeleton
from syncbud_core.compiler.validate import check, repair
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


# ---- D-092: ideas the drafts named but consensus dropped ------------------------------------


def draft(*labels: str) -> Skeleton:
    return Skeleton([(x, f"About {x}.") for x in labels])


async def test_D_092_a_dropped_draft_idea_is_offered_and_added_in_the_drafts_own_words() -> None:
    seen: list[list[str]] = []

    async def ask(concepts: list[str], dropped: list[str]) -> Any:
        seen.append(dropped)
        return reply((1, "Rewritten by the reviewer"), (1, "again"), (99, "Out of range"))

    known = SK.concepts[0][0]  # already in the map: never offered
    out = await recover_drafted(
        SK, [draft(known, "Tides"), draft("Tides", "Base rate")], HashEmbedder(), ask
    )
    assert seen == [["Tides - About Tides.", "Base rate - About Base rate."]]  # offered once
    assert out.concepts == [*SK.concepts, ("Base rate", "About Base rate.")]
    assert any(b == 5 for _, b in out.prereqs)  # wired into the DAG
    assert out.notes[-1] == "recovered draft concept: Base rate"


async def test_D_092_never_grows_past_the_cap_and_asks_nothing_when_nothing_was_dropped() -> None:
    async def many(concepts: list[str], dropped: list[str]) -> Any:
        return reply(*((i, "x") for i in range(5)))

    async def never(concepts: list[str], dropped: list[str]) -> Any:
        raise AssertionError("no call expected")

    full = draft(*(f"Kept {i} item{i}" for i in range(MAP_CAP - 2)))
    extra = draft(*(f"Dropped {i} thing{i}" for i in range(6)))
    out = await recover_drafted(full, [extra], HashEmbedder(), many)
    assert len(out.concepts) == MAP_CAP
    assert await recover_drafted(out, [extra], HashEmbedder(), never) is out
    assert await recover_drafted(SK, [SK], HashEmbedder(), never) is SK


class OneOddDraft(FakeLLM):
    """Only the first draft names "Base rate"; the reviewer picks it, or is down."""

    def __init__(self, down: bool = False) -> None:
        super().__init__()
        self.down, self.drafts = down, 0

    async def complete(self, req: Any) -> Any:
        out = await super().complete(req)
        if req.schema_name == "GraphSkeleton":
            self.drafts += 1
            if self.drafts == 1:
                sk = json.loads(out.text)
                sk["concepts"].append({"label": "Base rate", "summary": "How common it is."})
                return replace(out, text=json.dumps(sk))
        if "also\nproposed" in req.messages[0]["content"] and self.down:
            raise LLMError("down")
        return out


async def test_D_092_compile_recovers_a_single_draft_idea_and_survives_a_failure() -> None:
    for down in (False, True):
        # no source headings: only the recovery step can bring "Base rate" back
        only_drafts = replace(deps(OneOddDraft(down)), grounder=ground, recover=True)
        res = await compile_aim(only_drafts, "Understand Bayes' theorem")
        assert res.status == "ready" and res.graph is not None
        labels = [n["label"] for n in res.graph["nodes"]]
        assert ("Base rate" in labels) is not down


async def test_D_113_the_recovery_step_is_off_unless_an_eval_asks_for_it() -> None:
    llm = OneOddDraft()
    res = await compile_aim(replace(deps(llm), grounder=ground), "Understand Bayes' theorem")
    assert res.status == "ready" and res.graph is not None
    assert "Base rate" not in [n["label"] for n in res.graph["nodes"]]
    assert "CoverageAdditions" not in [schema for schema, _ in llm.routed]


async def test_D_092_a_recovered_basic_comes_before_what_needs_it_with_its_failure_mode() -> None:
    last = len(SK.concepts) - 1
    d = Skeleton(
        [("Counting outcomes", "Count the cases."), SK.concepts[0], SK.concepts[last]],
        [("Counting a case twice", [0, 1]), ("Unrelated slip", [1])],
        [(0, 1), (0, 2), (2, 0), (1, 2)],  # (2, 0) would close a cycle: left out
    )

    async def ask(concepts: list[str], dropped: list[str]) -> Any:
        return reply((0, "x"))

    out = await recover_drafted(SK, [d], HashEmbedder(), ask)
    new = len(SK.concepts)
    assert out.concepts[new][0] == "Counting outcomes"
    assert out.prereqs == [*SK.prereqs, (new, 0), (new, last)]  # no "nearest -> new" edge
    # the mode consensus lost with the concept is back; one it never needed is not added
    assert out.failure_modes == [("Counting a case twice", [new, 0])]
    assert check(repair(out)).ok


async def test_D_092_notes_stay_local_in_the_recovery_call() -> None:
    cloud = Provider("groq", "groq/test", hosted=True)
    for opted_in, expected in ((False, "m"), (True, "groq/test")):
        llm = OneOddDraft()
        config = RouterConfig(local=Provider("local", "m", hosted=False), hosted=(cloud,))
        d = Deps(Router(config, llm), HashEmbedder(), ground, FakeKernels())
        d.notes_to_hosted, d.recover = opted_in, True
        assert (await compile_aim(d, "Bayes", ["upload-1"])).status == "ready"
        # `ground` has no source headings, so this is the recovery call
        used = [model for schema, model in llm.routed if schema == "CoverageAdditions"]
        assert used == [expected]


def test_D_092_siblings_are_never_the_same_idea() -> None:
    assert same_idea("Definition of Supply", "Supply Definition")
    assert same_idea("What is a Residual?", "Residuals")
    assert not same_idea("Price Elasticity of Supply", "Price Elasticity of Demand")
    assert not same_idea("Determinants of Demand", "Determinants of Supply")
    assert not same_idea("Prior, Likelihood, and Posterior", "Prior probability")
    assert not same_idea("What is it?", "Overview")
    # review 7: word order, names and near-words
    for x, y in (
        ("P(A|B)", "P(B|A)"),
        ("p(a|b)", "p(b|a)"),
        ("Probability of A given B", "Probability of B given A"),
        ("Converting Binary to Decimal", "Converting Decimal to Binary"),
        ("Effect of Supply on Demand", "Effect of Demand on Supply"),
        ("Sum of Squares", "Square of Sum"),
        ("Vitamin A", "Vitamin"),
        ("Interest Rate", "Interest Rating"),
    ):
        assert not same_idea(x, y), (x, y)
    for x, y in (
        ("Shifts in Supply", "Supply Shifts"),
        ("Free\u2011Body Diagrams", "Free-Body Diagram"),
        ("Recursion vs. Iteration", "Recursion versus Iteration"),
        ("Newton's 2nd Law", "Newton\u2019s Second Law"),
        ("The Slope of a Line", "Slope of Line"),
        ("Impact of Rate", "Rate Effect"),
    ):
        assert same_idea(x, y), (x, y)


async def test_D_092_a_sibling_in_a_draft_never_links_the_recovered_concept() -> None:
    class Close(HashEmbedder):  # every label is near every other, as real siblings are
        async def embed(self, texts: Any) -> Any:
            return [[1.0, 0.0, 0.0] if "Tides" in t else [0.9, 0.43589, 0.0] for t in texts]

    sk = Skeleton([("Elasticity of Demand", "s"), ("Market", "s")], [], [(1, 0)])
    d = Skeleton([("Tides", "s"), ("Elasticity of Supply", "s")], [("Slip", [1])], [(0, 1), (1, 0)])

    async def ask(concepts: list[str], dropped: list[str]) -> Any:
        return reply((0, "x"))

    from unittest.mock import patch

    with patch("syncbud_core.compiler.coverage.leftovers", lambda mapped, vecs: [0]):
        out = await recover_drafted(sk, [d], Close(), ask)
    assert out.prereqs == [(1, 0), (0, 2)]  # only the nearest-concept link, no sibling's edge
    assert out.failure_modes == []


async def test_D_092_a_full_list_of_failure_modes_still_takes_the_recovered_ones() -> None:
    full = [
        (f"Mistake number {w}", [0])
        for w in ["one", "two", "three", "four", "five", "six", "seven", "eight"]
    ]
    sk = Skeleton(SK.concepts, full, SK.prereqs)
    d = Skeleton(
        [("Counting outcomes", "s"), ("Tides", "s")],
        [("Counting a case twice", [0]), ("Another slip", [0]), (full[2][0], [1])],
    )

    async def ask(concepts: list[str], dropped: list[str]) -> Any:
        return reply((0, "x"), (1, "x"))

    out = await recover_drafted(sk, [d], HashEmbedder(), ask)
    a, b = len(SK.concepts), len(SK.concepts) + 1
    assert out.failure_modes[2] == (full[2][0], [0, b])  # an existing mode gains the concept
    assert out.failure_modes[8:] == [("Counting a case twice", [a])]  # one per concept
    assert repair(out).failure_modes == [(x, sorted(i)) for x, i in out.failure_modes]


async def test_D_092_concepts_linked_only_to_each_other_still_join_the_map() -> None:
    d = Skeleton([("Counting outcomes", "s"), ("Tides", "s")], [], [(0, 1)])

    async def ask(concepts: list[str], dropped: list[str]) -> Any:
        return reply((0, "x"), (1, "x"))

    out = await recover_drafted(SK, [d], HashEmbedder(), ask)
    n = len(SK.concepts)
    extra = out.prereqs[len(SK.prereqs) :]
    assert extra[0] == (n, n + 1)
    assert len(extra) == 2 and extra[1][0] < n <= extra[1][1]  # one link from the map


async def _recover_into(modes: list[tuple[str, list[int]]], labels: list[str]) -> Skeleton:
    sk = Skeleton(SK.concepts, modes, SK.prereqs)
    drafted = [("Counting a case twice", list(range(len(labels))))]
    d = Skeleton([(x, "s") for x in labels], drafted)

    async def ask(concepts: list[str], dropped: list[str]) -> Any:
        return reply(*((k, "x") for k in range(len(labels))))

    return await recover_drafted(sk, [d], HashEmbedder(), ask)


async def test_D_092_a_full_failure_mode_makes_room_without_taking_a_last_one() -> None:
    n = len(SK.concepts)
    full = ("Counting a case twice", [0, 1, 2, 3, 4])
    # 2 has another mode, so 2 makes room; 3 and 4 keep the only one they have
    out = await _recover_into([full, ("Other", [2])], ["Counting outcomes"])
    assert out.failure_modes[0][1] == [0, 1, n, 3, 4]
    # nobody in the first full mode can spare theirs, but 9 in the second one can
    sk = Skeleton(
        [(f"idea {k}", "s") for k in range(10)],
        [full, ("Mixing up units", [5, 6, 7, 8, 9]), ("Other", [9])],
        [],
    )
    d = Skeleton([("Tides", "s")], [("Counting a case twice", [0]), ("Mixing up units", [0])])

    async def ask(concepts: list[str], dropped: list[str]) -> Any:
        return reply((0, "x"))

    two = await recover_drafted(sk, [d], HashEmbedder(), ask)
    assert [idx for _, idx in two.failure_modes[:2]] == [[0, 1, 2, 3, 4], [5, 6, 7, 8, 10]]
    # nobody can spare theirs: the mode stays as voted
    assert (await _recover_into([full], ["Counting outcomes"])).failure_modes == [full]
    # two recovered concepts: the second never pushes out the first
    out = await _recover_into([full, ("Other", [1, 2])], ["Counting outcomes", "Tides"])
    assert out.failure_modes[0][1] == [0, n + 1, n, 3, 4]
