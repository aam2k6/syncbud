"""D-042: precision and map size are measured with recall, and no prompt borrows from the
golden or held-out aims."""

from __future__ import annotations

import json
import pathlib
import re
from dataclasses import dataclass
from typing import Any

import pytest

from evals.harness import precision_summary
from evals.matcher import (
    JUDGE_SYSTEM,
    PRECISION_SYSTEM,
    JudgeMissError,
    LLMJudge,
    precision_of,
)

ROOT = pathlib.Path(__file__).resolve().parents[2]
AIM = "Read a topographic map"
LABELS = ["Contour line", "Contour interval", "Digital elevation models", "History of maps"]


@dataclass
class _Res:
    value: Any
    provider: str


class RatingRouter:
    """Rates by label: "Digital..." relevant but not intro, "History..." neither."""

    def __init__(self) -> None:
        self.calls: list[list[dict[str, str]]] = []

    async def structured(self, model: Any, name: str, schema: Any, msgs: Any, **k: Any) -> _Res:
        self.calls.append(msgs)
        data = json.loads(msgs[1]["content"].split(">", 1)[1].rsplit("<", 1)[0])
        ratings = []
        for n, lbl in data["concepts"].items():
            if lbl.startswith("History"):
                continue  # a missing rating must count against the map
            ratings.append(
                {
                    "concept": int(n),
                    "reason": "r",
                    "relevant": True,
                    "intro": not lbl.startswith("Digital"),
                }
            )
        return _Res(model.model_validate({"ratings": ratings}), "groq-oss120")


def test_D_042_precision_is_the_share_rated_relevant_and_intro() -> None:
    ok = {"relevant": True, "intro": True, "reason": "r"}
    adv = {"relevant": True, "intro": False, "reason": "advanced"}
    out = precision_of(["a", "b", "c", "d"], [ok, ok, ok, adv])
    assert out["precision"] == 0.75 and out["map_size"] == 4
    assert [o["label"] for o in out["off_aim"]] == ["d"]
    assert precision_of(["a", "b"], [ok, None])["precision"] is None  # pending is never a score


async def test_D_042_ratings_are_cached_per_label_and_replay_never_asks() -> None:
    router = RatingRouter()
    judge = LLMJudge(None, "record", router)
    got = await judge.rate(AIM, LABELS)
    assert len(router.calls) == 1  # one request for the whole map
    assert precision_of(LABELS, got)["precision"] == 0.5
    assert got[3] is not None and not got[3]["relevant"]  # no rating: counted as not relevant
    again = await judge.rate(AIM, [LABELS[1], LABELS[0]])  # another map, same labels: cached
    assert len(router.calls) == 1 and again[0] == got[1]
    judge.mode = "replay"
    with pytest.raises(JudgeMissError):
        await judge.rate(AIM, ["Map scale"])


async def test_D_042_collect_mode_queues_ratings_and_flush_answers_them() -> None:
    router = RatingRouter()
    judge = LLMJudge(None, "collect", router)
    assert await judge.rate(AIM, LABELS) == [None] * 4 and router.calls == []
    assert await judge.flush() == 1
    judge.mode = "replay"
    assert precision_of(LABELS, await judge.rate(AIM, LABELS))["precision"] == 0.5


def test_D_042_summary_reports_size_and_precision_with_recall() -> None:
    ready = [
        {"recall": 1.0, "map_size": 10, "precision": 0.9},
        {"recall": 0.6, "map_size": 14, "precision": 0.7},
    ]
    s = precision_summary(ready)
    assert s["mean_map_size"] == 12.0 and s["max_map_size"] == 14
    assert s["mean_precision"] == 0.8 and s["map_cap"] == 15
    assert precision_summary([*ready, {"map_size": 9, "precision": None}])["mean_precision"] is None


def _golden_terms() -> set[str]:
    terms: set[str] = set()
    for name in ("aims.jsonl", "heldout_aims.jsonl"):
        for line in (ROOT / "evals" / "golden" / name).read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            terms |= set(r["essential_concepts"]) | set(r.get("optional_concepts", []))
            for alias in (r.get("aliases") or {}).values():
                terms |= set(alias)
    # everyday single words ("work", "rate") are not borrowed examples
    return {t for t in terms if " " in t.strip() or len(t) >= 5}


def test_D_042_no_prompt_borrows_examples_from_golden_or_heldout_aims() -> None:
    from syncbud_core.prompts import VERSIONS

    folder = ROOT / "services" / "core" / "syncbud_core" / "prompts"
    texts = {f"{n}.v{v}": (folder / f"{n}.v{v}.txt").read_text() for n, v in VERSIONS.items()}
    texts |= {"JUDGE_SYSTEM": JUDGE_SYSTEM, "PRECISION_SYSTEM": PRECISION_SYSTEM}
    terms = _golden_terms()
    hits = {
        name: sorted(t for t in terms if re.search(rf"\b{re.escape(t.lower())}\b", text.lower()))
        for name, text in texts.items()
    }
    assert {k: v for k, v in hits.items() if v} == {}


async def test_run2_a_label_matched_to_an_essential_rated_off_aim_is_a_conflict() -> None:
    from evals.matcher import score_case

    class Emb:
        async def embed(self, texts: list[str]) -> list[list[float]]:
            return [[1.0, 0.0] for _ in texts]

    async def rate(aim: str, labels: Any) -> list[dict[str, Any] | None]:
        return [
            {"relevant": True, "intro": lbl != "Call Stack Mechanics", "reason": "r"}
            for lbl in labels
        ]

    row = {"aim": "Recursion in Python", "essential_concepts": ["call stack"]}
    out = await score_case(Emb(), None, row, ["Call Stack Mechanics", "Base case"], rate=rate)
    assert out["matched"]["call stack"][1] == "Call Stack Mechanics"
    assert out["precision_conflicts"] == [
        {
            "label": "Call Stack Mechanics",
            "relevant": True,
            "intro": False,
            "reason": "r",
            "essential": "call stack",
        }
    ]
    summary = precision_summary([out])
    assert summary["precision_conflicts"] == 1 and summary["precision_reliable"] is False


def test_run2_precision_is_unreliable_until_its_judge_version_is_validated() -> None:
    from evals import harness
    from evals.matcher import PRECISION_VERSION

    ok = {"map_size": 2, "precision": 1.0, "precision_conflicts": []}
    assert precision_summary([ok])["precision_reliable"] is (
        PRECISION_VERSION in harness.PRECISION_VALIDATED
    )
    assert PRECISION_VERSION not in harness.PRECISION_VALIDATED  # not yet: Akul's labels pending
