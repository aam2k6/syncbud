"""Recall matcher tiers (D-026). The real true/false calibration pairs run in the harness's
`matcher` suite (make eval-smoke), with the real embedder and the recorded judge."""

from __future__ import annotations

import json
import math
import pathlib as _pathlib
from dataclasses import dataclass
from typing import Any

import pytest

from evals.matcher import (
    AUTO_MATCH,
    JUDGE_FLOOR,
    JudgeItem,
    JudgeVerdict,
    LLMJudge,
    contains,
    match_concepts,
)

ROOT_EVALS = _pathlib.Path(__file__).resolve().parents[1]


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
        None,
        "record",
        FakeRouter(
            [
                {"item": 1, "reason": "same", "matches": [1]},
                {"item": 2, "reason": "out of range", "matches": [7]},
            ]
        ),
    )
    out, provider = await judge("How hash tables work", items)
    assert provider == "groq-oss120"
    assert out[0] == ("Hash Collision", "same")
    assert out[1][0] is None  # a number that names no candidate is no match
    assert out[2] == (None, "judge gave no decision for this item")
    assert [e["chose"] for e in judge.log] == ["Hash Collision", None, None]
    assert all(e["provider"] == "groq-oss120" for e in judge.log)


async def test_D_026_two_labels_can_cover_a_two_part_concept() -> None:
    items = [JudgeItem("shortage and surplus", [], [("Shortage", 0.8), ("Surplus", 0.8)])]
    judge = LLMJudge(
        None, "record", FakeRouter([{"item": 1, "reason": "both parts", "matches": [2, 1, 1]}])
    )
    out, _ = await judge("Supply and demand", items)
    assert out[0][0] == "Shortage + Surplus"
    JudgeVerdict.model_validate({"decisions": []})


class FlakyRouter(FakeRouter):
    def __init__(self, fails: int, provider: str = "groq-oss120") -> None:
        super().__init__([{"item": 1, "reason": "same", "matches": [1]}])
        self.fails, self.provider, self.calls = fails, provider, 0

    async def structured(self, model: Any, *a: Any, **k: Any) -> _Res:
        self.calls += 1
        if self.calls <= self.fails:
            raise RuntimeError("rate limited")
        return _Res(model.model_validate({"decisions": self.decisions}), self.provider)


async def test_D_026_judge_waits_for_the_strongest_model_never_a_weaker_one() -> None:
    import pytest

    from evals.matcher import JudgeUnavailableError

    slept: list[float] = []

    async def sleep(s: float) -> None:
        slept.append(s)

    items = [JudgeItem("collisions", [], [("Hash Collision", 0.81)])]
    judge = LLMJudge(None, "record", FlakyRouter(fails=2), sleep=sleep)
    out, provider = await judge("How hash tables work", items)
    assert out[0][0] == "Hash Collision" and provider == "groq-oss120" and len(slept) == 2

    with pytest.raises(JudgeUnavailableError):
        await LLMJudge(None, "record", FlakyRouter(fails=99), retries=1, sleep=sleep)("aim", items)
    with pytest.raises(JudgeUnavailableError):
        await LLMJudge(None, "record", FlakyRouter(fails=0, provider="local"), sleep=sleep)(
            "aim", items
        )


async def test_D_026_collect_then_flush_batches_and_replay_never_asks() -> None:
    import pytest

    from evals.matcher import JudgeMissError

    router = FlakyRouter(fails=0)
    judge = LLMJudge(None, "collect", router)
    items = [JudgeItem("collisions", [], [("Hash Collision", 0.81)])]
    out, provider = await judge("How hash tables work", items)
    assert out == [(None, "pending")] and router.calls == 0
    assert await judge.flush() == 1 and router.calls == 1
    judge.mode = "replay"
    again = [JudgeItem("collisions", [], [("Hash Collision", 0.5)])]  # scores are not the key
    out, provider = await judge("How hash tables work", again)
    assert out[0][0] == "Hash Collision" and provider == "groq-oss120" and router.calls == 1
    with pytest.raises(JudgeMissError):
        await judge("Another aim", items)


class PendingFor:
    """A collect-mode judge whose cassette answers only some candidate lists."""

    def __init__(self, known: dict[tuple[str, tuple[str, ...]], str | None]) -> None:
        self.known = known

    async def __call__(
        self, aim: str, items: list[JudgeItem]
    ) -> tuple[list[tuple[str | None, str]], str]:
        out: list[tuple[str | None, str]] = []
        pending = False
        for it in items:
            k = (it.concept, tuple(c for c, _ in it.candidates))
            if k in self.known:
                out.append((self.known[k], "recorded"))
            else:
                out.append((None, "pending"))
                pending = True
        return out, "pending" if pending else "fake-judge"


async def test_run2_quadratics_the_subset_never_scores_above_the_full_map() -> None:
    from evals.matcher import score_case

    # run 2: the subset's candidate list had a recorded answer, the full map's was pending
    emb = TableEmbedder({"Splitting the middle term": 0.87, "Graphs of parabolas": 0.7})
    row = {"aim": "Solve quadratics", "essential_concepts": ["factoring"]}
    labels = ["Splitting the middle term", "Graphs of parabolas"]
    added = frozenset({"Graphs of parabolas"})
    judge = PendingFor({("factoring", ("Splitting the middle term",)): "Splitting the middle term"})
    out = await score_case(emb, judge, row, labels, added)
    assert out["recall"] is None and out["recall_without_source_concepts"] is None  # was 0 / 1.0
    # once judged, the subset reuses the full map's decision: no second, different call
    both = ("Splitting the middle term", "Graphs of parabolas")
    judge = PendingFor({("factoring", both): None, **judge.known})
    out = await score_case(emb, judge, row, labels, added)
    assert out["recall"] == 0.0 and out["recall_without_source_concepts"] == 0.0


async def test_run2_a_concept_covered_by_an_added_label_is_matched_again_without_it() -> None:
    from evals.matcher import score_case

    emb = TableEmbedder({"Splitting the middle term": 0.87, "Graphs of parabolas": 0.9})
    row = {"aim": "Solve quadratics", "essential_concepts": ["factoring"]}
    labels = ["Splitting the middle term", "Graphs of parabolas"]
    both = ("Graphs of parabolas", "Splitting the middle term")
    judge = PendingFor({("factoring", both): "Graphs of parabolas"})
    out = await score_case(emb, judge, row, labels, frozenset({"Graphs of parabolas"}))
    assert out["recall"] == 1.0 and out["recall_without_source_concepts"] is None  # asked again
    judge.known[("factoring", ("Splitting the middle term",))] = None
    out = await score_case(emb, judge, row, labels, frozenset({"Graphs of parabolas"}))
    assert out["recall"] == 1.0 and out["recall_without_source_concepts"] == 0.0
    assert out["judged_without_source_concepts"][0]["chose"] is None


async def test_run2_a_pending_decision_is_unknown_never_a_miss() -> None:
    from evals.harness import summarise_aims
    from evals.matcher import score_case

    # "Quadratic Formula" is found by containment; factoring waits for the judge
    emb = TableEmbedder({"Splitting the middle term": 0.87, "Quadratic Formula": 0.5})
    row = {"aim": "Solve quadratics", "essential_concepts": ["factoring", "quadratic formula"]}
    out = await score_case(
        emb, PendingFor({}), row, ["Splitting the middle term", "Quadratic Formula"]
    )
    assert out["recall"] is None and out["recall_without_source_concepts"] is None
    assert out["recall_pending"] == ["factoring"] and out["missing"] == []
    done = {"id": "a", "status": "ready", "seconds": 1, "details_complete": 1.0, "recall": 1.0}
    summary = summarise_aims([done, {**done, "id": "b", **out}], total=2)
    assert summary["mean_recall"] is None and summary["recall_pending_aims"] == ["b"]


async def test_run2_collect_mode_uses_recorded_answers_and_queues_only_the_rest() -> None:
    judge = LLMJudge(None, "collect")
    done = JudgeItem("prior probability", [], [("Prior", 0.8)])
    done.aim = "Bayes"
    judge.cache[done.key()] = {"chose": "Prior", "reason": "same", "provider": "groq-oss120"}
    new = JudgeItem("likelihood", [], [("Evidence", 0.7)])
    got, provider = await judge("Bayes", [done, new])
    assert got == [("Prior", "same"), (None, "pending")]  # not both pending
    assert provider == "groq-oss120,pending" and list(judge.queue) == [new.key()]


def test_run2_a_pending_sub_metric_is_never_shown_as_zero() -> None:
    from evals.harness import summarise_aims

    a = {"id": "a", "status": "ready", "seconds": 1, "details_complete": 1.0, "recall": 1.0}
    b = {**a, "id": "b", "recall_without_source_concepts": None}
    out = summarise_aims([a, b], total=2)
    assert out["mean_recall"] == 1.0
    assert out["mean_recall_without_source_concepts"] is None
    assert out["recall_pending_aims"] == ["b"]
    part = summarise_aims([a], total=15)  # partial: no headline sub-metric either
    assert part["mean_recall_without_source_concepts"] is None
    assert part["partial_mean_recall_without_source_concepts"] == 1.0


async def test_2A_a_link_labelled_not_the_same_is_never_a_match() -> None:
    from evals.matcher import rejected_links, score_case

    assert ("worst case", "Upper Bound Property") in rejected_links("big-o")
    emb = TableEmbedder(
        {"Upper Bound Property": 0.8, "Worst-Case Input": 0.75, "Big-O Notation": 0.5}
    )
    row = {"id": "big-o", "aim": "Big-O notation", "essential_concepts": ["worst case"]}
    judge = RecordingJudge({"worst case": "Upper Bound Property"})  # the judge's wrong link
    out = await score_case(emb, judge, row, ["Upper Bound Property", "Big-O Notation"])
    assert out["recall"] == 0.0 and out["missing"] == ["worst case"]
    # another label can still cover it
    judge = RecordingJudge({"worst case": "Worst-Case Input"})
    out = await score_case(emb, judge, row, ["Upper Bound Property", "Worst-Case Input"])
    assert out["matched"]["worst case"][1] == "Worst-Case Input"


async def test_D_096_a_rejected_link_in_another_word_order_is_rejected_too() -> None:
    from evals.matcher import score_case

    c = "shift of a curve versus movement along it"  # "Shift in Demand" is the blocked pair
    emb = TableEmbedder({"Demand Shifts": 0.8, "Shifts vs. Movements": 0.75})
    row = {"id": "supply-demand", "aim": "Supply and demand", "essential_concepts": [c]}
    out = await score_case(emb, RecordingJudge({c: "Demand Shifts"}), row, ["Demand Shifts"])
    assert out["missing"] == [c]
    judge = RecordingJudge({c: "Shifts vs. Movements"})  # different words: not blocked
    out = await score_case(emb, judge, row, ["Demand Shifts", "Shifts vs. Movements"])
    assert out["matched"][c][1] == "Shifts vs. Movements"


async def test_D_096_a_label_with_the_words_outside_the_brackets_is_shown_to_the_judge() -> None:
    from evals.matcher import core_words, match_concepts

    c = "stack overflow (non-terminating recursion)"
    near = {f"Recursion {k}": 0.9 - k / 100 for k in range(4)}
    emb = TableEmbedder({**near, "Stack Overflow": 0.77, "Unrelated": 0.7})
    judge = OfferedJudge({c: ["Stack Overflow"]})
    (m,) = await match_concepts(
        emb, "Recursion", [c], [*near, "Unrelated", "Stack Overflow"], {}, judge
    )
    assert m.label == "Stack Overflow"
    assert [x for x, _ in judge.seen[0].candidates] == [*near, "Stack Overflow"]  # one extra only
    assert core_words("O(n)") == set() and core_words("base case") == set()


def test_2A_precision_splits_are_by_row_not_by_aim() -> None:
    from evals.precision_check import load

    dev, check = load("dev"), load("check")
    assert all(r["split"] == "dev" for r in dev) and all(r["split"] == "check" for r in check)
    both = {r["aim_id"] for r in dev} & {r["aim_id"] for r in check}
    assert "quadratics" in both  # an aim can have rows in both; the row decides


def test_2A_D_089_only_marked_links_override_scoring() -> None:
    import json

    from evals.matcher import rejected_links

    rows = [
        json.loads(x)
        for x in (ROOT_EVALS / "golden" / "matcher_pairs.jsonl").read_text().splitlines()
        if x.strip()
    ]
    assert (
        sum(1 for r in rows if r.get("scoring_override")) == 19
    )  # 2A (10) + D-089 (4) + D-090 (2) + D-096 (3)
    # a hand-written validation pair is never an override
    assert ("separate chaining", "Open Addressing") not in rejected_links("hash-tables")


class OfferedJudge:
    """Like a real judge: picks only among the candidates it is shown, in a preference order."""

    def __init__(self, prefer: dict[str, list[str]]) -> None:
        self.prefer = prefer
        self.seen: list[JudgeItem] = []

    async def __call__(
        self, aim: str, items: list[JudgeItem]
    ) -> tuple[list[tuple[str | None, str]], str]:
        self.seen += items
        out: list[tuple[str | None, str]] = []
        for it in items:
            offered = [c for c, _ in it.candidates]
            want = [x for x in self.prefer.get(it.concept, []) if x in offered]
            out.append((want[0] if want else None, "because"))
        return out, "fake-judge"


async def test_2A_the_subset_never_brings_a_rejected_label_back() -> None:
    from evals.matcher import score_case

    # "worst case" is found only via an added label; without it, the subset must not fall
    # back to the rejected "Upper Bound Property" (the judge would pick it if offered)
    emb = TableEmbedder({"Upper Bound Property": 0.8, "Worst-Case Inputs Chosen": 0.9})
    row = {"id": "big-o", "aim": "Big-O notation", "essential_concepts": ["worst case"]}
    judge = OfferedJudge({"worst case": ["Upper Bound Property", "Worst-Case Inputs Chosen"]})
    labels = ["Upper Bound Property", "Worst-Case Inputs Chosen"]
    added = frozenset({"Worst-Case Inputs Chosen"})
    out = await score_case(emb, judge, row, labels, added)
    assert out["recall"] == 1.0  # via the added label, after the rejection
    assert out["recall_without_source_concepts"] == 0.0
    # offered once, in the full map, before it was rejected; never again after that
    offered = [c for it in judge.seen[1:] for c, _ in it.candidates]
    assert "Upper Bound Property" not in offered


async def test_2A_a_new_link_after_a_rejection_is_listed_for_review() -> None:
    from evals.matcher import score_case

    class FirstThenSecond(RecordingJudge):
        async def __call__(self, aim: str, items: list[JudgeItem]) -> Any:
            picks = []
            for it in items:
                names = [c for c, _ in it.candidates]
                picks.append(
                    (
                        "Upper Bound Property"
                        if "Upper Bound Property" in names
                        else "Worst-Case Input",
                        "r",
                    )
                )
            return picks, "fake-judge"

    emb = TableEmbedder({"Upper Bound Property": 0.8, "Worst-Case Input": 0.75})
    row = {"id": "big-o", "aim": "Big-O notation", "essential_concepts": ["worst case"]}
    out = await score_case(
        emb, FirstThenSecond({}), row, ["Upper Bound Property", "Worst-Case Input"]
    )
    assert out["relinked_after_rejection"] == [
        {"concept": "worst case", "rejected": "Upper Bound Property", "now": "Worst-Case Input"}
    ]


def test_D_089_rejected_links_and_removed_aliases_stay_out() -> None:
    import json

    from evals.matcher import rejected_links

    assert ("force", "Newton's second law statement") in rejected_links("newton-2")
    assert ("net force", "Newton's second law statement") in rejected_links("newton-2")
    assert ("carbon dioxide fixation", "Calvin Cycle Process") in rejected_links("photosynthesis")
    assert ("quadratic formula", "Derivation of quadratic formula") in rejected_links("quadratics")
    aims = {
        r["id"]: r
        for r in map(json.loads, (ROOT_EVALS / "golden" / "aims.jsonl").read_text().splitlines())
    }
    gone = [
        ("big-o", "worst case", "upper bound"),
        ("supply-demand", "shift of a curve versus movement along it", "shift in demand/supply"),
        ("compound-interest", "exponential growth", "interest on interest"),
        ("bayes", "marginal probability of the evidence", "evidence"),
    ]
    for aim, concept, alias in gone:
        assert alias not in aims[aim].get("aliases", {}).get(concept, [])


async def test_D_091_follow_up_questions_are_answered_in_the_same_run() -> None:
    from evals.rescore import answer_all

    class Asks(LLMJudge):
        async def flush(self) -> int:
            for k in self.queue:
                self.cache[k] = {"chose": None, "reason": "r", "provider": "p", "judge": "j"}
            self.queue = {}
            return 1

    judge = Asks(None, "collect")
    first = JudgeItem("a", [], [("x", 0.7), ("y", 0.7)])
    follow_up = JudgeItem("a", [], [("y", 0.7)])  # only asked once `first` is answered

    async def collect() -> None:
        _, provider = await judge("aim", [first])
        if provider == "p":
            await judge("aim", [follow_up])

    assert await answer_all(collect, judge) == 2
    judge.mode = "replay"
    await judge("aim", [first, follow_up])  # no JudgeMissError: both are recorded


async def test_D_091_questions_that_never_settle_fail_loudly() -> None:
    import pytest

    from evals.rescore import MAX_ROUNDS, answer_all

    judge = LLMJudge(None, "collect")
    rounds = 0

    async def collect() -> None:
        nonlocal rounds
        rounds += 1
        judge.rate_queue["k"] = ("aim", "label")

    async def flush() -> int:
        judge.rate_queue.clear()
        return 1

    judge.flush = flush  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="open questions"):
        await answer_all(collect, judge)
    assert rounds == MAX_ROUNDS + 1


async def test_D_095_story_pairs_reach_the_judge_with_their_own_aim_text() -> None:
    from evals.rescore import check_pairs

    class Emb:
        async def embed(self, texts: list[str]) -> list[list[float]]:
            return [[1.0, 0.0] if i % 2 else [0.8, 0.6] for i, _ in enumerate(texts)]

    seen: set[str] = set()

    async def judge(aim: str, items: list[JudgeItem]) -> Any:
        seen.add(aim)
        return [(None, "no") for _ in items], "fake"

    out = await check_pairs(Emb(), judge, "matcher_pairs_stories.jsonl")  # type: ignore[arg-type]
    assert "Tell me the story of Macbeth" in seen
    assert out["missed_true"] > 0 and out["false_matches"] == 0 and out["passed"] is False


class _Oracle:
    """A judge that knows every label's answer, except where told to be wrong."""

    def __init__(self, wrong: set[tuple[str, str]] | None = None, pending: str = "") -> None:
        self.wrong, self.pending = wrong or set(), pending
        self.seen: list[JudgeItem] = []
        rows = _pair_rows()
        self.same = {(r["concept"], r["label"]): bool(r["same"]) for r in rows}

    async def __call__(self, aim: str, items: list[JudgeItem]) -> Any:
        self.seen += items
        out: list[tuple[str | None, str]] = []
        for it in items:
            pair = (it.concept, it.candidates[0][0])
            yes = self.same[pair] != (pair in self.wrong)
            if it.concept == self.pending:
                out.append((None, "pending"))
            else:
                out.append((pair[1] if yes else None, "x"))
        return out, "fake"


class _Near:
    """Every text is close enough to be asked about, never close enough to match by itself."""

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0]] * (len(texts) - 1) + [[0.8, 0.6]]


def _pair_rows() -> list[dict[str, Any]]:
    path = _pathlib.Path(__file__).resolve().parents[1] / "golden" / "matcher_pairs.jsonl"
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


CALVIN = ("Calvin cycle", "Light-Independent Reactions")
OVERRULED = ("quadratic formula", "Derivation of quadratic formula")


async def _pairs(judge: _Oracle, known: list[dict[str, str]] | None = None) -> dict[str, Any]:
    from evals.rescore import check_pairs

    return await check_pairs(_Near(), judge, known=known or [])  # type: ignore[arg-type]


def _ordinary(same: bool) -> tuple[str, str]:
    from evals.matcher import contains

    return next(
        (r["concept"], r["label"])
        for r in _pair_rows()
        if r["same"] is same
        and not r.get("scoring_override")
        and not contains(r["concept"], r["label"])
        and (r["concept"], r["label"]) != CALVIN
    )


async def test_D_114_a_perfect_judge_passes_and_no_pair_is_left_out() -> None:
    judge = _Oracle()
    out = await _pairs(judge)
    assert out["passed"] is True and out["n"] == out["correct"] == 113
    assert sum(1 for r in _pair_rows() if r.get("scoring_override") and r["same"] is False) == 19
    assert any(it.aliases for it in judge.seen)  # asked as scoring asks
    assert CALVIN in {(it.concept, it.candidates[0][0]) for it in judge.seen}  # without aliases


@pytest.mark.parametrize("pair", [OVERRULED, _ordinary(True), _ordinary(False), CALVIN])
async def test_D_114_one_wrong_answer_fails_the_gate(pair: tuple[str, str]) -> None:
    out = await _pairs(_Oracle({pair}))
    assert out["passed"] is False
    assert {(w["concept"], w["label"]) for w in out["wrong"]} == {pair}
    if pair == CALVIN:  # an alias decides it in scoring; the judge alone is still tested
        assert out["correct"] == 113 and out["judge_only_wrong"] == 1


async def test_D_114_a_pending_answer_fails_the_gate() -> None:
    out = await _pairs(_Oracle(pending=OVERRULED[0]))
    assert out["passed"] is False and out["pending"] > 0


async def test_D_114_only_the_accepted_failure_itself_passes() -> None:
    row = next(r for r in _pair_rows() if (r["concept"], r["label"]) == OVERRULED)
    known = [{"gate": "pairs", "aim": row["aim"], "concept": OVERRULED[0], "label": OVERRULED[1]}]
    accepted = await _pairs(_Oracle({OVERRULED}), known)
    assert accepted["passed"] is True and len(accepted["known_failures"]) == 1
    assert accepted["correct"] == 112  # still counted as wrong
    other = await _pairs(_Oracle({_ordinary(False)}), known)  # as many wrong, but another one
    assert other["passed"] is False
    assert (await _pairs(_Oracle(), known))["passed"] is False  # right now: take it off the list


def test_ADR_012_exactly_four_failures_are_accepted_and_no_fifth() -> None:
    from evals.rescore import known_failures

    names = {(x["gate"], x["concept"], x["label"]) for x in known_failures()}
    assert names <= {
        ("pairs", "shift of a curve versus movement along it", "Shifts in Demand"),
        ("pairs", *OVERRULED),
        ("pairs", "oxygen release", "Water splitting (photolysis)"),
        ("judge_only", *CALVIN),
    }
