"""Recall matcher tiers (D-026). The real true/false calibration pairs run in the harness's
`matcher` suite (make eval-smoke), with the real embedder and the recorded judge."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from evals.matcher import (
    AUTO_MATCH,
    JUDGE_FLOOR,
    JudgeItem,
    JudgeVerdict,
    LLMJudge,
    contains,
    match_concepts,
)


class TableEmbedder:
    """Concept texts point along x; a label's vector has the given cosine with them."""

    def __init__(self, cos: dict[str, float]) -> None:
        self.cos = cos

    async def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            c = self.cos.get(t)
            out.append([1.0, 0.0] if c is None else [c, math.sqrt(1 - c * c)])
        return out


class RecordingJudge:
    def __init__(self, pick: dict[str, str | None]) -> None:
        self.pick = pick
        self.seen: list[JudgeItem] = []

    async def __call__(
        self, aim: str, items: list[JudgeItem]
    ) -> tuple[list[tuple[str | None, str]], str]:
        self.seen += items
        return [(self.pick.get(it.concept), "because") for it in items], "fake-judge"


def test_D_026_containment_is_strict() -> None:
    assert contains("base case", "Base Case Requirement")
    assert contains("reversible reaction", "Reversible Reactions")
    assert contains("prior probability", "Prior Probability")
    # a label that adds a real word is a topic or a sibling, not a name: the judge decides
    assert not contains("linear time", "Time Complexity")
    assert not contains("mass", "Variable mass systems")
    assert not contains("collisions", "Hash Collision")
    assert not contains("posterior probability", "Prior Probability")


async def test_D_026_tiers_auto_judge_and_floor() -> None:
    emb = TableEmbedder({"Near Copy": AUTO_MATCH + 0.01, "Borderline": 0.8, "Far": 0.5})
    judge = RecordingJudge({"b": "Borderline"})
    got = await match_concepts(emb, "aim", ["a"], ["Near Copy", "Far"], judge=judge)
    assert (got[0].found, got[0].how) == (True, "embedding")
    assert judge.seen == []  # auto matches never reach the judge

    got = await match_concepts(emb, "aim", ["b"], ["Borderline", "Far"], judge=judge)
    assert (got[0].found, got[0].how, got[0].label) == (True, "judge", "Borderline")
    assert got[0].judged is not None and got[0].judged["provider"] == "fake-judge"
    assert [c[0] for c in judge.seen[0].candidates] == ["Borderline"]  # "Far" is below the floor


async def test_D_026_below_floor_never_matches_and_never_asks() -> None:
    emb = TableEmbedder({"Far": JUDGE_FLOOR - 0.01})
    judge = RecordingJudge({"a": "Far"})
    got = await match_concepts(emb, "aim", ["a"], ["Far"], judge=judge)
    assert not got[0].found and judge.seen == []


async def test_D_026_judge_can_reject_and_aliases_count() -> None:
    emb = TableEmbedder({"Borderline": 0.8})
    judge = RecordingJudge({})
    got = await match_concepts(emb, "aim", ["a"], ["Borderline"], judge=judge)
    assert not got[0].found and got[0].judged is not None and got[0].judged["chose"] is None

    got = await match_concepts(
        emb,
        "aim",
        ["prior probability"],
        ["Base Rate"],
        aliases={"prior probability": ["base rate"]},
    )
    assert (got[0].found, got[0].how) == (True, "contains")


@dataclass
class _Res:
    value: Any
    provider: str


class FakeRouter:
    def __init__(self, decisions: list[dict[str, Any]]) -> None:
        self.decisions = decisions

    async def structured(self, model: Any, *a: Any, **k: Any) -> _Res:
        return _Res(model.model_validate({"decisions": self.decisions}), "groq-oss120")


async def test_D_026_llm_judge_maps_numbers_and_logs_every_decision() -> None:
    items = [
        JudgeItem("collisions", [], [("Hash Collision", 0.81), ("Open Addressing", 0.7)]),
        JudgeItem("buckets", [], [("Associative Array", 0.6)]),
        JudgeItem("load factor", [], [("Dynamic Resizing", 0.6)]),
    ]
    judge = LLMJudge(
        FakeRouter(
            [
                {"item": 1, "reason": "same", "match": 1},
                {"item": 2, "reason": "out of range", "match": 7},
            ]
        )
    )
    out, provider = await judge("How hash tables work", items)
    assert provider == "groq-oss120"
    assert out[0] == ("Hash Collision", "same")
    assert out[1][0] is None  # a number that names no candidate is no match
    assert out[2] == (None, "judge gave no decision for this item")
    assert [e["chose"] for e in judge.log] == ["Hash Collision", None, None]
    assert all(e["provider"] == "groq-oss120" for e in judge.log)
    JudgeVerdict.model_validate({"decisions": []})
