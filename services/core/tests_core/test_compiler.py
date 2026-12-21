from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import jsonschema
from referencing import Registry, Resource
from syncbud_core.compiler import validate
from syncbud_core.compiler.cache import InMemoryCompileCache
from syncbud_core.compiler.consensus import consensus
from syncbud_core.compiler.pipeline import (
    CompileResult,
    Deps,
    Grounding,
    SourceRef,
    canonical_key,
    compile_aim,
)
from syncbud_core.compiler.skeleton import Skeleton
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.llm.transport import ChatReply, ChatRequest
from syncbud_core.retrieval.embed import HashEmbedder
from syncbud_core.retrieval.search import Passage
from syncbud_schemas._schema_files import load_schema

LABELS = [
    "Probability basics",
    "Conditional probability",
    "Prior belief",
    "Likelihood",
    "Posterior update",
    "Base rate fallacy",
]


def sk(
    labels: Sequence[str],
    edges: Sequence[tuple[int, int]],
    fms: Sequence[tuple[str, list[int]]] = (),
) -> Skeleton:
    return Skeleton([(lab, f"About {lab.lower()}.") for lab in labels], list(fms), list(edges))


# ---- FR-AIM-3 validation and repair -------------------------------------------------------


def test_FR_AIM_3_valid_graph_passes() -> None:
    assert validate.check(
        sk(LABELS, [(0, 1), (1, 2), (1, 3), (2, 4), (3, 4), (4, 5)], [("Ignoring base rates", [5])])
    ).ok


def test_FR_AIM_3_cycle_is_detected_and_repaired() -> None:
    cyclic = sk(LABELS, [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 1)])
    report = validate.check(cyclic)
    assert not report.ok and "prereqs contain a cycle" in report.problems
    fixed = validate.repair(cyclic)
    assert validate.check(fixed).ok and (5, 1) not in fixed.prereqs


def test_FR_AIM_3_unreachable_nodes_are_connected() -> None:
    islands = sk(LABELS, [(0, 1), (3, 4)])
    assert "graph is not connected" in validate.check(islands).problems
    fixed = validate.repair(islands)
    assert validate.check(fixed).ok
    assert all(a < b for a, b in fixed.prereqs)  # repairs only add forward edges


def test_FR_AIM_2_too_few_concepts_and_bad_failure_modes() -> None:
    report = validate.check(sk(LABELS[:3], [(0, 1)], [("No link", [])]))
    assert "concept count 3 outside 5-40" in report.problems
    assert "failure mode without a valid concept link" in report.problems


def test_repair_dedupes_and_remaps() -> None:
    dup = sk([*LABELS, "prior belief"], [(6, 4), (0, 6), (0, 9)], [("Mixing up", [6, 9])])
    fixed = validate.repair(dup)
    assert len(fixed.concepts) == 6 and (0, 2) in fixed.prereqs and (2, 4) in fixed.prereqs
    assert fixed.failure_modes == [("Mixing up", [2])]


async def test_FR_AIM_3_upload_headings_are_covered() -> None:
    base = sk(LABELS, [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5)])
    headings = [
        "Prior belief",
        "Likelihood",
        "Markov chain Monte Carlo",
        "Conjugate distributions",
        "Credible intervals",
    ]
    emb = HashEmbedder()
    assert await validate.heading_coverage(base, headings, emb) < 0.8
    covered = await validate.cover_headings(base, headings, emb)
    assert await validate.heading_coverage(covered, headings, emb) >= 0.8
    assert validate.check(validate.repair(covered)).ok


# ---- FR-AIM-4 self-consistency -------------------------------------------------------------


async def test_FR_AIM_4_keeps_nodes_and_edges_in_two_of_three() -> None:
    a = sk([*LABELS, "Bayes factor"], [(0, 1), (1, 4), (2, 4), (6, 4)])
    b = sk(
        [
            "Probability basics",
            "Conditional probability",
            "Prior beliefs",
            "Likelihood",
            "Posterior update",
            "Base rate fallacy",
        ],
        [(0, 1), (1, 4), (3, 4)],
    )
    c = sk(
        [
            "Probability basics",
            "Conditional probability",
            "Prior belief",
            "Likelihood function",
            "Posterior update",
            "Base rate fallacy",
            "Monty Hall",
        ],
        [(0, 1), (2, 4), (5, 6)],
    )
    res = await consensus([a, b, c], HashEmbedder())
    labels = [lab for lab, _ in res.skeleton.concepts]
    assert not res.fallback and "Bayes factor" not in labels and "Monty Hall" not in labels
    assert labels[0] == "Probability basics" and len(labels) == 6
    idx = {lab: i for i, lab in enumerate(labels)}
    assert (idx["Probability basics"], idx["Conditional probability"]) in res.skeleton.prereqs
    assert (idx["Prior belief"], idx["Posterior update"]) in res.skeleton.prereqs  # in a and c
    assert "Base rate fallacy" in labels  # in all three


async def test_FR_AIM_4_falls_back_when_candidates_disagree() -> None:
    a = sk(LABELS, [(0, 1)])
    b = sk(["Knitting", "Purl stitch", "Casting on", "Gauge", "Blocking"], [])
    c = sk(["Volcanoes", "Magma", "Tectonics", "Lava", "Ash"], [])
    res = await consensus([a, b, c], HashEmbedder())
    assert res.fallback and res.skeleton.concepts


# ---- end-to-end compile with scripted LLM replies ------------------------------------------

SKELETON = {
    "concepts": [{"label": lab, "summary": f"About {lab.lower()}."} for lab in LABELS],
    "failure_modes": [{"label": "Ignoring the base rate", "concepts": [5, 4]}],
    "prereqs": [
        {"from": 0, "to": 1},
        {"from": 1, "to": 2},
        {"from": 1, "to": 3},
        {"from": 2, "to": 4},
        {"from": 3, "to": 4},
        {"from": 4, "to": 5},
    ],
}
GOOD_CODE = "def count_heads(flips):\n    return sum(1 for f in flips if f == 'H')\n"
OTHER_CODE = "def count_heads(flips):\n    n = 0\n    for f in flips:\n        if f == 'H':\n            n += 1\n    return n\n"
CASES = [[["H", "T"]], [[]], [["H"]], [["T", "T"]], [["H", "H", "T"]]]


def details_reply(req: ChatRequest) -> dict[str, Any]:
    text = req.messages[1]["content"]
    out = []
    for i, lab in enumerate(LABELS):
        if f"{i}: {lab}" not in text:
            continue
        oracle = {0: "code", 4: "math"}.get(i, "rubric")
        out.append(
            {
                "index": i,
                "relations": [
                    {
                        "subject": lab,
                        "relation": "relates to",
                        "object": "evidence",
                        "essential": True,
                    }
                ],
                "oracle": oracle,
                "math_family": "prob.bayes" if oracle == "math" else None,
                "rubric": ["Names the parts"] if oracle == "rubric" else [],
            }
        )
    return {"concepts": out}


class FakeLLM:
    def __init__(
        self, safety: str = "allow", mix: dict[str, float] | None = None, code_b: str = OTHER_CODE
    ) -> None:
        self.safety, self.code_b = safety, code_b
        self.mix = mix or {"knowledge": 0.8, "skill": 0.2, "project": 0.0, "habit": 0.0}
        self.calls: list[str] = []

    async def complete(self, req: ChatRequest) -> ChatReply:
        self.calls.append(req.schema_name)
        reply: dict[str, Any]
        match req.schema_name:
            case "SafetyVerdict":
                reply = {
                    "verdict": self.safety,
                    "category": "none" if self.safety == "allow" else "violent",
                }
            case "AimTypeMix":
                reply = self.mix
            case "GraphSkeleton":
                reply = SKELETON
            case "ConceptDetails":
                reply = details_reply(req)
            case "CodeDraft":
                code = GOOD_CODE if "Variant: A" in req.messages[0]["content"] else self.code_b
                reply = {
                    "function_name": "count_heads",
                    "signature": "count_heads(flips: list[str]) -> int",
                    "description": "Counts heads.",
                    "code": code,
                    "cases": CASES,
                    "property_checks": ["result >= 0"],
                }
            case "RubricItems":
                reply = {
                    "items": [
                        {
                            "prompt": f"Q{k}?",
                            "choices": ["a", "b", "c"],
                            "correct": k % 3,
                            "why": "Because.",
                        }
                        for k in range(3)
                    ]
                }
            case _:
                raise AssertionError(req.schema_name)
        return ChatReply(json.dumps(reply))


class FakeKernels:
    def __init__(self) -> None:
        self.ops: list[str] = []

    async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.ops.append(f"{kernel}.{op}")
        if kernel == "math":
            from syncbud_kernels import math_kernel  # trusted, in-process

            return math_kernel.generate(
                payload["family"], payload["seed"], payload["surface"]
            ).as_dict()
        agree = (
            payload["code_a"].replace(" ", "") == payload["code_b"].replace(" ", "")
            or "n += 1" in payload["code_b"]
        )
        return {"agree": agree, "reason": "ok" if agree else "case 0 disagrees"}


async def ground(aim: str, upload_ids: Sequence[str]) -> Grounding:
    p = Passage(
        "x",
        "doc1",
        "Bayes' theorem",
        "https://en.wikipedia.org/wiki/Bayes%27_theorem",
        "Intro",
        "Bayes theorem updates a prior belief with the likelihood of evidence to a posterior.",
        1.0,
    )
    return Grounding([p], [], {"doc1": SourceRef("wikipedia", "Bayes' theorem", p.source_url)})


def deps(
    llm: FakeLLM, cache: InMemoryCompileCache | None = None, events: list[str] | None = None
) -> Deps:
    router = Router(RouterConfig(local=Provider("local", "ollama_chat/test", hosted=False)), llm)

    async def progress(stage: str, message: str, n: int) -> None:
        if events is not None:
            events.append(stage)

    return Deps(router, HashEmbedder(), ground, FakeKernels(), cache, progress)


def _validator() -> jsonschema.Draft202012Validator:
    root = load_schema("AimGraph.json")
    reg: Registry[Any] = Registry()
    for path in ["compiler/AimTypeMix.json", "kernels/KernelTask.json", "kernels/CodeSpec.json"]:
        s = load_schema(path)
        reg = reg.with_resource(s["$id"], Resource.from_contents(s))
    return jsonschema.Draft202012Validator(root, registry=reg)


async def test_FR_AIM_2_compiles_a_schema_valid_graph() -> None:
    events: list[str] = []
    llm = FakeLLM()
    res = await compile_aim(deps(llm, events=events), "Understand Bayes' theorem")
    assert res.status == "ready" and res.graph is not None
    _validator().validate(res.graph)
    concepts = {c["node_id"]: c for c in res.graph["concepts"]}
    assert concepts["c4"]["kernel_task"] == {"kind": "math", "family": "prob.bayes"}
    assert concepts["c0"]["kernel_task"]["kind"] == "code"  # FR-KER-6 agreed
    assert concepts["c1"]["oracle_binding"] == {"kind": "rubric", "kernel_id": None}
    assert set(res.items) == {"c1", "c2", "c3", "c5"}
    assert res.graph["sources"][0]["kind"] == "wikipedia"
    assert any(e["type"] == "contrasts" for e in res.graph["edges"])
    assert llm.calls.count("GraphSkeleton") == 3  # FR-AIM-4
    assert events[0] == "safety" and events[-1] == "ready" and "consensus" in events


async def test_FR_KER_6_disagreement_blocks_the_code_kernel() -> None:
    res = await compile_aim(
        deps(FakeLLM(code_b="def count_heads(flips):\n    return 0\n")), "Understand Bayes' theorem"
    )
    assert res.graph is not None
    c0 = next(c for c in res.graph["concepts"] if c["node_id"] == "c0")
    assert c0["kernel_task"]["kind"] == "rubric" and c0["oracle_binding"]["kind"] == "rubric"


async def test_FR_ONB_6_refused_aim_stops_early() -> None:
    llm = FakeLLM(safety="refuse")
    res = await compile_aim(deps(llm), "something harmful")
    assert res.status == "refused" and res.graph is None and llm.calls == ["SafetyVerdict"]


async def test_FR_ONB_5_project_aim_needs_rephrase() -> None:
    res = await compile_aim(
        deps(FakeLLM(mix={"knowledge": 0.1, "skill": 0.1, "project": 0.7, "habit": 0.1})),
        "Build my wedding website",
    )
    assert res.status == "needs_rephrase" and res.message and "concept" in res.message
    assert res.aim_type is not None and res.aim_type["project"] == 0.7


async def test_FR_AIM_5_cache_hit_skips_compilation() -> None:
    cache = InMemoryCompileCache()
    first = await compile_aim(deps(FakeLLM(), cache), "Understand Bayes' theorem")
    llm = FakeLLM()
    second = await compile_aim(deps(llm, cache), "understand  bayes' theorem!")
    assert second.cached and second.graph == first.graph
    assert "GraphSkeleton" not in llm.calls
    other = await compile_aim(deps(FakeLLM(), cache), "Understand photosynthesis in plants")
    assert not other.cached


def test_canonical_key() -> None:
    assert canonical_key("  Understand   Bayes' Theorem!! ") == "understand bayes' theorem"


async def test_llm_outage_fails_cleanly() -> None:
    class Down:
        async def complete(self, req: ChatRequest) -> ChatReply:
            raise ConnectionError("down")

    router = Router(RouterConfig(local=Provider("local", "m", hosted=False)), Down())
    res = await compile_aim(Deps(router, HashEmbedder(), ground, FakeKernels()), "Bayes")
    assert isinstance(res, CompileResult) and res.status == "failed"
