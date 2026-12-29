from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import jsonschema
import pytest
from pydantic import ValidationError
from referencing import Registry, Resource
from syncbud_core.compiler import validate
from syncbud_core.compiler.cache import InMemoryCompileCache
from syncbud_core.compiler.consensus import consensus
from syncbud_core.compiler.kernels import KernelUnavailableError
from syncbud_core.compiler.pipeline import (
    CompileResult,
    Deps,
    FillResult,
    canonical_key,
    compile_aim,
    details_ask,
    fill_concepts,
    skeleton_of,
    tidy_additions,
    tidy_details,
    tidy_quiz,
    tidy_skeleton,
)
from syncbud_core.compiler.skeleton import Skeleton
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.llm.transport import ChatReply, ChatRequest
from syncbud_core.retrieval.embed import HashEmbedder
from syncbud_core.testing import LABELS, FakeKernels, FakeLLM, ground
from syncbud_schemas._schema_files import load_schema
from syncbud_schemas.compiler.ConceptDetails import ConceptDetails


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


async def test_FR_AIM_4_D_028_falls_back_when_consensus_keeps_too_little() -> None:
    shared = ["Sorted list", "Middle element", "Compare target", "Halve range", "Stop when empty"]
    a = sk([*shared, "Array", "Index", "Loop", "Bounds", "Log time", "Recursion"], [])
    b = sk([*shared, "Vector", "Pointer", "Cycle", "Limits", "Growth", "Iteration"], [])
    c = sk([*shared, "Table", "Offset", "Repeat", "Edges", "Speed", "Base case"], [])
    res = await consensus([a, b, c], HashEmbedder())
    # 5 shared concepts is the absolute minimum, but under 60% of an 11-concept draft
    assert res.fallback and len(res.skeleton.concepts) == 11


# ---- end-to-end compile with scripted LLM replies ------------------------------------------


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
    assert canonical_key("  Understand   Bayes' Theorem!! ") == "bayes' theorem"
    # ADR-009: intent words and filler go, so phrasings of one topic share a key
    assert canonical_key("Explain binary search with examples") == "binary search"
    assert canonical_key("How does binary search work?") == "binary search"
    assert canonical_key("what is pH") == "ph"
    assert canonical_key("Binary search trees") == "binary search trees"


async def test_llm_outage_fails_cleanly() -> None:
    class Down:
        async def complete(self, req: ChatRequest) -> ChatReply:
            raise ConnectionError("down")

    router = Router(RouterConfig(local=Provider("local", "m", hosted=False)), Down())
    res = await compile_aim(Deps(router, HashEmbedder(), ground, FakeKernels()), "Bayes")
    assert isinstance(res, CompileResult) and res.status == "failed"


def test_code_text_undoes_fences_and_escaped_newlines() -> None:
    from syncbud_core.compiler.pipeline import code_text

    one_line = "def f(x):\\n    return x + 1"
    assert code_text(one_line) == "def f(x):\n    return x + 1\n"
    assert (
        code_text("```python\ndef f(x):\n    return '\\n'\n```") == "def f(x):\n    return '\\n'\n"
    )
    # real newlines present: escaped sequences inside strings are left alone
    assert code_text("def f():\n    return 'a\\nb'\n") == "def f():\n    return 'a\\nb'\n"


# ---- ADR-008: uploaded notes stay local unless the learner opted in ----------------------


def _hosted_router(llm: FakeLLM) -> Router:
    return Router(
        RouterConfig(
            local=Provider("local", "ollama_chat/test", hosted=False),
            hosted=(Provider("groq", "groq/test", hosted=True),),
        ),
        llm,
    )


def _after_grounding(llm: FakeLLM) -> set[str]:
    gates = {"SafetyVerdict", "AimTypeMix"}
    return {model for schema, model in llm.routed if schema not in gates}


async def test_ADR_008_notes_stay_local_by_default() -> None:
    llm = FakeLLM()
    d = Deps(_hosted_router(llm), HashEmbedder(), ground, FakeKernels())
    res = await compile_aim(d, "Bayes", ["upload-1"])
    assert res.status == "ready"
    assert _after_grounding(llm) == {"ollama_chat/test"}
    # the gates see only the aim text, so they may still use the hosted tier
    assert ("SafetyVerdict", "groq/test") in llm.routed


async def test_ADR_008_opt_in_or_no_notes_may_use_the_hosted_tier() -> None:
    llm = FakeLLM()
    d = Deps(_hosted_router(llm), HashEmbedder(), ground, FakeKernels(), notes_to_hosted=True)
    assert (await compile_aim(d, "Bayes", ["upload-1"])).status == "ready"
    assert _after_grounding(llm) == {"groq/test"}
    llm2 = FakeLLM()
    d2 = Deps(_hosted_router(llm2), HashEmbedder(), ground, FakeKernels())
    assert (await compile_aim(d2, "Bayes")).status == "ready"
    assert _after_grounding(llm2) == {"groq/test"}


# ---- D-025: drafts plan from the aim; Wikipedia grounds what follows ---------------------


class _Capture(FakeLLM):
    def __init__(self) -> None:
        super().__init__()
        self.prompts: dict[str, list[str]] = {}

    async def complete(self, req: ChatRequest) -> ChatReply:
        text = "\n".join(str(m["content"]) for m in req.messages)
        self.prompts.setdefault(req.schema_name, []).append(text)
        return await super().complete(req)


async def test_D_025_drafts_see_uploads_but_not_wikipedia_passages() -> None:
    from syncbud_core.compiler.pipeline import Grounding, SourceRef
    from syncbud_core.retrieval.search import Passage

    wiki = Passage("w", "doc-w", "Bayes' theorem", None, "History", "WIKI-PASSAGE-TEXT", 1.0)
    notes = Passage("u", "doc-u", "notes.md", None, "Priors", "UPLOAD-PASSAGE-TEXT", 0.9)

    async def grounder(aim: str, upload_ids: Sequence[str]) -> Grounding:
        refs = {
            "doc-w": SourceRef("wikipedia", "Bayes' theorem", None),
            "doc-u": SourceRef("upload", "notes.md", None),
        }
        return Grounding([wiki, notes], ["Priors"], refs)

    llm = _Capture()
    d = Deps(
        Router(RouterConfig(local=Provider("local", "m", hosted=False)), llm),
        HashEmbedder(),
        grounder,
        FakeKernels(),
    )
    res = await compile_aim(d, "Bayes", ["upload-1"])
    assert res.status == "ready" and res.graph is not None
    drafts = llm.prompts["GraphSkeleton"]
    assert len(drafts) == 3
    assert all("UPLOAD-PASSAGE-TEXT" in p and "WIKI-PASSAGE-TEXT" not in p for p in drafts)
    # Wikipedia still grounds the graph: it is listed as a source (FR-AIM-1)
    assert {s["kind"] for s in res.graph["sources"]} == {"wikipedia", "upload"}


class _SlowBigBatches(FakeLLM):
    """A CPU model that times out on any ConceptDetails call with more than 2 concepts."""

    def __init__(self) -> None:
        super().__init__()
        self.detail_sizes: list[int] = []

    async def complete(self, req: ChatRequest) -> ChatReply:
        if req.schema_name == "ConceptDetails":
            n = sum(1 for line in req.messages[1]["content"].splitlines() if line[:1].isdigit())
            self.detail_sizes.append(n)
            if n > 2:
                raise TimeoutError
        return await super().complete(req)


async def test_D_032_timed_out_detail_batches_are_retried_split() -> None:
    llm = _SlowBigBatches()
    res = await compile_aim(deps(llm), "Understand Bayes' theorem")
    assert res.status == "ready" and res.graph is not None
    assert llm.detail_sizes[:2] == [3, 3] and all(n <= 2 for n in llm.detail_sizes[2:])
    for c in res.graph["concepts"]:  # every concept kept its own details, not the fallback
        assert not (len(c["relations"]) == 1 and c["relations"][0]["relation"] == "means"), c[
            "node_id"
        ]


async def test_D_093_local_details_start_small_and_hosted_ones_stay_at_six() -> None:
    llm = _SlowBigBatches()
    await compile_aim(deps(llm), "Understand Bayes' theorem")
    assert max(llm.detail_sizes) == 3  # local: a full batch would run past its timeout on CPU
    hosted = _SlowBigBatches()
    d = deps(hosted)
    p = Provider("h", "groq/m", hosted=True)
    d.router = Router(RouterConfig(d.router.config.local, hosted=(p,)), hosted)
    d.notes_to_hosted = True
    await compile_aim(d, "Understand Bayes' theorem")
    assert hosted.detail_sizes[0] == 6  # hosted: fewer requests against the daily quota


async def test_D_093_opted_out_notes_use_the_small_local_calls() -> None:
    llm = _SlowBigBatches()
    d = Deps(_hosted_router(llm), HashEmbedder(), ground, FakeKernels())
    await compile_aim(d, "Bayes", ["upload-1"])  # hosted is up, but these notes stay local
    assert max(llm.detail_sizes) == 3


async def test_D_093_a_large_hosted_call_never_falls_back_to_the_cpu() -> None:
    class HostedDown(_SlowBigBatches):
        async def complete(self, req: ChatRequest) -> ChatReply:
            if req.schema_name == "ConceptDetails" and req.model.startswith("groq"):
                raise ConnectionError("down")
            return await super().complete(req)

    llm = HostedDown()
    res = await compile_aim(
        Deps(_hosted_router(llm), HashEmbedder(), ground, FakeKernels()), "Bayes"
    )
    assert res.status == "ready" and max(llm.detail_sizes) == 2  # sizes the local model was sent


def _detail(index: int, *marks: bool | None) -> dict[str, Any]:
    rels = [
        {"subject": "a", "relation": f"r{k}", "object": "b"}
        | ({} if m is None else {"essential": m})
        for k, m in enumerate(marks)
    ]
    return {
        "index": index,
        "relations": rels,
        "oracle": "rubric",
        "math_family": None,
        "rubric": [],
    }


def test_D_111_without_any_mark_the_first_fact_is_the_essential_one() -> None:
    out = tidy_details({"concepts": [_detail(0, None, None, None)]}, drop=True)
    assert [r["essential"] for r in out["concepts"][0]["relations"]] == [True, False, False]
    ConceptDetails.model_validate(out)
    # a mark the model did make is never overruled, and nothing is invented for an empty concept
    for c in (_detail(1, False, False), _detail(2, None, False), _detail(3)):
        assert tidy_details({"concepts": [c]}, drop=False)["concepts"] == [c]
    # malformed replies are left for the schema check: an error here would lose the whole call
    bad: list[Any] = [5, "x", None, [1], [{"essential": []}], [{"essential": {}}, {}], [{}, "x"]]
    for rels in bad:
        c = {**_detail(4), "relations": rels}
        out = tidy_details({"concepts": [c, _detail(5, True)]}, drop=True)
        assert [x["index"] for x in out["concepts"]] == [5]


def test_D_093_usable_concepts_of_a_partly_invalid_reply_are_kept() -> None:
    reply = {"concepts": [_detail(0, True, None), _detail(1, False, None), _detail(2, True)]}
    out = tidy_details(reply, drop=True)
    # 0: an unmarked fact beside a marked one is not essential; 1: one marked as not essential and
    # none as essential, ask again
    assert [c["index"] for c in out["concepts"]] == [0, 2]
    assert [r["essential"] for r in out["concepts"][0]["relations"]] == [True, False]
    ConceptDetails.model_validate(out)
    # last round: nothing is dropped silently, so the reply is still invalid and gets repaired
    last = tidy_details(reply, drop=False)
    assert [c["index"] for c in last["concepts"]] == [0, 1, 2]
    with pytest.raises(ValidationError):
        ConceptDetails.model_validate(last)
    # no usable concept: the repair call sees the whole reply
    assert len(tidy_details({"concepts": [_detail(1, False)]}, drop=True)["concepts"]) == 1
    assert tidy_details([1], drop=True) == [1]
    assert tidy_details({"concepts": ["x"]}, drop=True) == {"concepts": ["x"]}


class _NoDetails(FakeLLM):
    """A CPU model whose ConceptDetails calls for some concepts always time out."""

    def __init__(self, failing: set[str]) -> None:
        super().__init__()
        self.failing = failing

    async def complete(self, req: ChatRequest) -> ChatReply:
        if req.schema_name == "ConceptDetails" and any(
            lbl in req.messages[1]["content"] for lbl in self.failing
        ):
            raise TimeoutError
        return await super().complete(req)


async def test_D_032_missing_details_make_the_map_partial_and_uncached() -> None:
    cache = InMemoryCompileCache()
    events: list[str] = []
    res = await compile_aim(
        deps(_NoDetails({LABELS[2], LABELS[3]}), cache, events), "Understand Bayes"
    )
    assert res.status == "partial" and res.graph is not None
    assert res.preparing == ["c2", "c3"]  # the two whose calls failed
    assert res.message == "2 of 6 concepts are still being prepared."
    assert res.key_vector is None and events[-1] == "partial"
    assert cache.rows == []  # a partial map never enters the shared cache
    # with every detail present the same aim is "ready" and cacheable
    ok = await compile_aim(deps(FakeLLM(), cache), "Understand Bayes")
    assert ok.status == "ready" and ok.preparing == [] and len(cache.rows) == 1


async def test_D_036_fill_rebuilds_only_the_preparing_concepts() -> None:
    res = await compile_aim(deps(_NoDetails({LABELS[2], LABELS[3]})), "Understand Bayes")
    assert res.status == "partial" and res.graph is not None
    graph = res.graph
    sk = skeleton_of(graph)
    assert [c[0] for c in sk.concepts] == [
        n["label"] for n in graph["nodes"] if n["type"] == "Concept"
    ]
    # the model has recovered: the fill call is small and returns real details
    llm = _SlowBigBatches()
    filled = await fill_concepts(deps(llm), "Understand Bayes", graph, res.preparing, upload_ids=[])
    assert filled.missing == [] and set(filled.concepts) == {"c2", "c3"}
    assert all(n <= 2 for n in llm.detail_sizes)  # starts with the small calls
    for nid, entry in filled.concepts.items():
        assert not (len(entry["relations"]) == 1 and entry["relations"][0]["relation"] == "means")
        assert entry["node_id"] == nid and entry["kernel_task"]["kind"] in {
            "math",
            "code",
            "rubric",
        }
    patched = {
        **graph,
        "concepts": [filled.concepts.get(c["node_id"], c) for c in graph["concepts"]],
    }
    _validator().validate(patched)  # still a valid AimGraph


async def test_D_036_fill_that_still_fails_reports_the_missing_concepts() -> None:
    res = await compile_aim(deps(_NoDetails({LABELS[2], LABELS[3]})), "Understand Bayes")
    assert res.graph is not None
    filled = await fill_concepts(
        deps(_NoDetails({LABELS[2]})), "Understand Bayes", res.graph, res.preparing, upload_ids=[]
    )
    assert filled.missing == ["c2"] and set(filled.concepts) == {"c3"}
    assert await fill_concepts(
        deps(FakeLLM()), "x", res.graph, ["zz"], upload_ids=[]
    ) == FillResult({}, {}, [])


async def test_D_037_exact_phrasing_cache_hit_calls_no_model() -> None:
    cache = InMemoryCompileCache()
    await compile_aim(deps(FakeLLM(), cache), "Understand Bayes' theorem")
    llm = FakeLLM()
    events: list[str] = []
    hit = await compile_aim(deps(llm, cache, events), "understand  bayes' theorem!")
    assert hit.cached and hit.status == "ready" and hit.aim_type is not None
    assert llm.calls == []  # no safety, no aim type: this exact phrasing passed both before
    assert events == ["safety", "ready"]  # first progress is still immediate


async def test_D_037_another_phrasing_is_safety_checked_then_served() -> None:
    cache = InMemoryCompileCache()
    first = await compile_aim(deps(FakeLLM(), cache), "Understand Bayes' theorem")
    _key, vec, result = cache.rows[0]
    cache.rows[0] = ("bayes rule", vec, result)  # same topic vector, different phrasing
    llm = FakeLLM()
    hit = await compile_aim(deps(llm, cache), "Understand Bayes' theorem")
    assert hit.cached and hit.graph == first.graph
    assert llm.calls == ["SafetyVerdict"]  # the aim type comes from the cached map
    refused = await compile_aim(deps(FakeLLM(safety="refuse"), cache), "Understand Bayes' theorem")
    assert refused.status == "refused" and not refused.cached


class _NoEmbed(HashEmbedder):
    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise ConnectionError("retrieval role down")


async def test_D_037_embeddings_down_still_runs_the_safety_gate() -> None:
    d = deps(FakeLLM(safety="refuse"), InMemoryCompileCache())
    d.embedder = _NoEmbed()
    res = await compile_aim(d, "harmful")
    assert res.status == "refused"


class LosesOneDraft(FakeLLM):
    """The first GraphSkeleton call fails twice in a row (first try and repair retry)."""

    def __init__(self) -> None:
        super().__init__()
        self.failures = 2
        self.seeds: list[int | None] = []

    async def complete(self, req: ChatRequest) -> ChatReply:
        if req.schema_name == "GraphSkeleton":
            self.seeds.append(req.seed)
            if self.failures:
                self.failures -= 1
                return ChatReply("{not json")
        return await super().complete(req)


async def test_FR_AIM_4_D_041_a_lost_draft_is_retried_once_with_a_new_seed() -> None:
    llm = LosesOneDraft()
    res = await compile_aim(deps(llm), "Understand Bayes' theorem")
    assert res.status == "ready"
    # 3 drafts asked; one lost after its repair retry; one more draft on a new seed
    assert len(llm.seeds) == 3 + 1 + 1
    assert llm.seeds.count(4) == 1  # the retry draws a seed no first draft used


# ---- D-042 map cap ---------------------------------------------------------------------------


def test_D_042_truncate_keeps_the_first_concepts_and_their_links() -> None:
    from syncbud_core.compiler.skeleton import MAP_CAP

    labels = [f"Idea {i}" for i in range(MAP_CAP + 3)]
    big = sk(
        labels, [(0, 1), (1, MAP_CAP + 1)], [("Mix-up", [2, MAP_CAP + 2]), ("Late", [MAP_CAP])]
    )
    cut = big.truncate(MAP_CAP)
    assert cut.labels() == labels[:MAP_CAP] and cut.prereqs == [(0, 1)]
    assert cut.failure_modes == [("Mix-up", [2])]  # "Late" lost its only concept
    assert big.truncate(100) is big


async def test_D_042_consensus_keeps_at_most_the_cap_best_supported_first() -> None:
    from syncbud_core.compiler.skeleton import MAP_CAP

    shared = [f"Shared idea {chr(65 + i)}" for i in range(MAP_CAP + 2)]
    a = sk([*shared, "Only in a"], [])
    b = sk([*shared[: MAP_CAP - 1], "Only in b"], [])
    c = sk([*shared], [])
    res = await consensus([a, b, c], HashEmbedder())
    labels = res.skeleton.labels()
    assert not res.fallback and len(labels) == MAP_CAP
    # the clusters all three drafts share beat those only two have
    assert set(shared[: MAP_CAP - 1]) <= set(labels)


async def test_D_042_coverage_adds_only_up_to_the_cap() -> None:
    from syncbud_core.compiler.coverage import cover_topics
    from syncbud_core.compiler.skeleton import MAP_CAP

    full = sk([f"Idea {i}" for i in range(MAP_CAP)], [])
    asked: list[int] = []

    async def ask(concepts: list[str], topics: list[str]) -> Any:
        asked.append(1)
        raise AssertionError("no room: the model is never asked")

    out = await cover_topics(full, ["Glaciers", "Volcanic arcs"], "Read a map", HashEmbedder(), ask)
    assert out is full and asked == []


class _TableEmbedder:
    """Each text maps to a fixed 2-d unit vector; texts given the same angle are identical."""

    def __init__(self, angle: dict[str, float]) -> None:
        self.angle = angle

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        import math

        return [[math.cos(self.angle[t]), math.sin(self.angle[t])] for t in texts]


async def test_D_086_reworded_failure_modes_from_drafts_merge_into_one() -> None:
    import math

    from syncbud_core.compiler.consensus import SAME_FAILURE_MODE, dedupe_failure_modes

    near = math.acos(SAME_FAILURE_MODE) * 0.9  # just inside the threshold
    far = math.acos(SAME_FAILURE_MODE) * 1.1  # just outside
    fms = [
        ("Confusing P(A|B) with P(B|A)", [0]),
        ("Ignoring the base rate", [1]),
        ("Swapping P(A|B) with P(B|A)", [2]),
        ("Omitting the normalising constant", [3]),
    ]
    emb = _TableEmbedder(
        {
            "Confusing P(A|B) with P(B|A)": 0.0,
            "Swapping P(A|B) with P(B|A)": near,
            "Ignoring the base rate": 1.5,
            "Omitting the normalising constant": 1.5 + far,
        }
    )
    got = await dedupe_failure_modes(fms, emb)
    assert got == [
        ("Confusing P(A|B) with P(B|A)", [0, 2]),  # first label stays, concepts united
        ("Ignoring the base rate", [1]),
        ("Omitting the normalising constant", [3]),  # just outside: a distinct mode
    ]


async def test_D_086_labels_differing_by_a_key_word_never_merge_however_similar() -> None:
    from syncbud_core.compiler.consensus import dedupe_failure_modes, same_wording

    # the reviewer's pairs: the real embedder scores them 0.887-0.994
    pairs = [
        ("Confusing P(A|B) with P(A and B)", "Confusing P(A|B) with P(B|A)"),
        ("Off-by-one in lower bound", "Off-by-one in upper bound"),
        ("Confusing a demand curve shift", "Confusing a supply curve shift"),
        ("Treating velocity as a scalar", "Treating acceleration as a scalar"),
        ("Confusing mass with weight", "Confusing mass with inertia"),
        # review 2: opposite meanings, an added verb, a changed preposition
        ("Ignoring friction", "Assuming friction"),
        ("Forgetting to compound monthly", "Compounding monthly"),
        ("Omitting units", "Mixing units"),
        ("Dividing by the sample size", "Dividing in the sample size"),
    ]
    for a, b in pairs:
        assert not same_wording(a, b)
        emb = _TableEmbedder({a: 0.0, b: 0.0})  # identical vectors: cosine 1.0
        assert len(await dedupe_failure_modes([(a, [0]), (b, [1])], emb)) == 2
    # run 2's reworded repeats: only generic words differ
    assert same_wording("Confusing P(A|B) with P(B|A)", "Swapping P(A|B) with P(B|A)")
    assert same_wording(
        "Omitting the effect of compounding frequency",
        "Ignoring the impact of compounding frequency",
    )
    assert same_wording(
        "Off-by-one errors in midpoint computation", "Off-by-one errors in midpoint calculation"
    )
    # conservative: a rewording with other verbs and words stays two modes
    assert not same_wording(
        "Applying binary search to unsorted data", "Assuming binary search works on unsorted data"
    )


async def test_D_086_a_merged_mode_keeps_its_own_concepts_first() -> None:
    from syncbud_core.compiler.consensus import dedupe_failure_modes

    a, b = "Confusing P(A|B) with P(B|A)", "Swapping P(A|B) with P(B|A)"
    got = await dedupe_failure_modes(
        [(a, [6, 7, 8, 9, 10]), (b, [0])], _TableEmbedder({a: 0, b: 0})
    )
    assert got == [(a, [6, 7, 8, 9, 10])]  # never [0, 6, 7, 8, 9]


async def test_D_086_the_built_map_merges_reworded_failure_modes(monkeypatch: Any) -> None:
    """Wiring: the merge runs when the map is built, on every path (consensus, fallback,
    single draft), after the prompts that list failure modes."""
    import syncbud_core.compiler.consensus as cons
    import syncbud_core.testing as fake

    two = [
        {"label": "Ignoring the base rate", "concepts": [5, 4]},
        {"label": "Overlooking the base rate", "concepts": [5, 3]},
    ]
    monkeypatch.setitem(fake.SKELETON, "failure_modes", two)
    monkeypatch.setattr(cons, "SAME_FAILURE_MODE", 0.0)  # HashEmbedder: wording decides
    res = await compile_aim(deps(FakeLLM()), "Understand Bayes' theorem")
    assert res.graph is not None
    fms = [n for n in res.graph["nodes"] if n["type"] == "FailureMode"]
    assert [n["label"] for n in fms] == ["Ignoring the base rate"]
    targets = sorted(e["target"] for e in res.graph["edges"] if e["source"] == fms[0]["id"])
    assert targets == ["c3", "c4", "c5"]


def _quiz(n: int) -> dict[str, Any]:
    return {"prompt": f"Q{n}?", "choices": ["a", "b", "c"], "correct": n % 3, "why": "Because."}


def test_D_109_a_wrapped_quiz_is_unwrapped_and_bad_questions_are_left_out() -> None:
    items = [_quiz(n) for n in range(4)]
    wrapped = {"type": "object", "properties": {"items": items, "required": ["items"]}}
    assert tidy_quiz(wrapped) == {"items": items}
    long = {**_quiz(4), "why": "x" * 2000}
    assert tidy_quiz({"items": [long, *items]}) == {"items": items}
    few = {"items": [long, *items[:3]]}
    assert tidy_quiz(few) == few  # fewer than 4 usable: the repair call is still made
    assert tidy_quiz({"properties": {"items": {"type": "array"}}}) == {
        "properties": {"items": {"type": "array"}}
    }
    assert tidy_quiz([1]) == [1]


def test_D_109_minus_one_means_none_of_these_and_nothing_else_is_lost() -> None:
    real = {"topic": 1, "label": "Kept", "summary": "x" * 900}  # too long: still a repair call
    none = {"topic": -1, "label": "x", "summary": "y"}
    copied = {"topic": -1, "label": "sorted list Requirement", "summary": "y"}
    twice = {"topic": -1, "label": "Same", "summary": "y"}
    listed = ["Same", "Kept", "Same", "Sorted List Requirement"]
    out = tidy_additions({"additions": [none, copied, twice, real]}, listed)
    assert out == {"additions": [{**copied, "topic": 3}, real]}
    # source headings are shown bare: only the whole heading is word for word
    dash = {"topic": -1, "label": "Insertion - deletion", "summary": "y"}
    part = {"topic": -1, "label": "Trees", "summary": "y"}
    out = tidy_additions({"additions": [dash, part]}, ["Trees - AVL", "Insertion - deletion"])
    assert out == {"additions": [{**dash, "topic": 1}]}
    mode = {"label": "Mixes up a and b", "concepts": [-1, 2]}
    ok = {"label": "Another", "concepts": [1]}
    out = tidy_skeleton({"concepts": [], "failure_modes": [mode, {}, ok], "prereqs": []})
    assert out["failure_modes"] == [{**mode, "concepts": [2]}, ok]
    bad = [{"concepts": [k]} for k in range(7)]  # seven without a label: ask again, lose none
    assert len(tidy_skeleton({"failure_modes": [ok, *bad]})["failure_modes"]) == 8
    assert tidy_skeleton({"failure_modes": [bad[0]]})["failure_modes"] == [bad[0]]


def test_D_109_a_local_concept_without_a_real_family_becomes_a_quiz() -> None:
    c = _detail(0, True) | {"oracle": "math", "math_family": "prob.convergence"}
    del c["rubric"]
    out = tidy_details({"concepts": [c]}, drop=True)["concepts"][0]
    assert (out["oracle"], out["math_family"], out["rubric"]) == ("rubric", None, [])
    good = _detail(0, True) | {"oracle": "math", "math_family": "prob.bayes"}
    assert tidy_details({"concepts": [good]}, drop=True)["concepts"][0] == good


@pytest.mark.parametrize("down", [False, True])
async def test_D_109_a_first_code_draft_that_fails_its_own_cases_is_the_last(down: bool) -> None:
    class Failing(FakeKernels):
        async def _run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
            if op == "differential":
                if down:
                    raise KernelUnavailableError("down")
                return {"agree": False, "reason": "case 0 raised an error"}
            return await super()._run(kernel, op, payload)

    normal, llm = FakeLLM(), FakeLLM()
    await compile_aim(deps(normal), "Bayes")
    d = deps(llm)
    d.kernels = Failing()
    res = await compile_aim(d, "Bayes")
    drafts = normal.calls.count("CodeDraft")
    assert drafts >= 2 and llm.calls.count("CodeDraft") == drafts // 2
    assert res.status == ("partial" if down else "ready")


async def test_D_109_only_the_local_details_call_leaves_out_the_rubric() -> None:
    schema, msgs = details_ask("Bayes", "0: Prior - belief")
    item = schema["properties"]["concepts"]["items"]
    assert "rubric" not in item["properties"] and "rubric" not in item["required"]
    assert "criteria" not in msgs[0]["content"]
    whole = load_schema("compiler/ConceptDetails.json")["properties"]["concepts"]["items"]
    assert "rubric" in whole["properties"]


async def test_D_109_a_local_map_without_rubric_criteria_builds_them_from_its_relations() -> None:
    class Short(FakeLLM):
        async def complete(self, req: Any) -> Any:
            reply = await super().complete(req)
            if req.schema_name != "ConceptDetails":
                return reply
            body = json.loads(reply.text)
            for c in body["concepts"]:
                c.pop("rubric")
            return ChatReply(json.dumps(body))

    res = await compile_aim(deps(Short()), "Bayes")
    assert res.status == "ready" and res.graph is not None
    rubrics = [c["kernel_task"] for c in res.graph["concepts"]]
    rubrics = [t["rubric"] for t in rubrics if t["kind"] == "rubric"]
    assert rubrics and all(r[0].startswith("Explains that ") for r in rubrics)
