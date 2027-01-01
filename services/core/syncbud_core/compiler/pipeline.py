"""The aim compiler as a LangGraph state graph (FR-AIM-1..6, FR-ONB-5, FR-ONB-6, FR-KER-6).

safety -> classify -> cache -> ground -> candidates (3) -> consensus -> validate/repair
-> details (batches of <= 6) -> kernels (math check, code differential) -> rubric items
-> assemble. Each stage reports progress. The LLM proposes; schemas, graph checks and kernels
decide. Nothing unverified reaches the learner: a code concept whose two implementations
disagree falls back to a rubric oracle.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, TypedDict

import structlog
from pydantic import ValidationError
from syncbud_schemas._schema_files import load_schema
from syncbud_schemas.AimGraph import AimGraph
from syncbud_schemas.compiler.CodeDraft import CodeDraft
from syncbud_schemas.compiler.ConceptDetails import ConceptDetails
from syncbud_schemas.compiler.CoverageAdditions import CoverageAdditions
from syncbud_schemas.compiler.GraphSkeleton import FailureMode, GraphSkeleton
from syncbud_schemas.compiler.QuizReview import QuizReview
from syncbud_schemas.compiler.RubricItems import Item as QuizItem
from syncbud_schemas.compiler.RubricItems import RubricItems
from syncbud_schemas.compiler.RubricItemsBatch import RubricItemsBatch
from syncbud_schemas.compiler.RubricItemsLong import RubricItemsLong

from .. import prompts
from ..llm import LLMError, Router
from ..retrieval.embed import Embedder, cosine
from ..retrieval.search import Passage
from . import gates, quiz_check, validate
from .consensus import consensus, dedupe_failure_modes
from .coverage import MAX_ADDITIONS, cover_topics, recover_drafted
from .families import family_fits
from .items import (
    also_right,
    catch_all,
    names_a_position,
    only_letters,
    right_choice,
    same_number_once,
    stands_out,
    unlabelled,
)
from .kernels import KernelCallError, KernelClient, KernelUnavailableError
from .skeleton import MAX_CONCEPTS, Skeleton, clean_text

log = structlog.get_logger()

CANDIDATES = 3
# Concepts asked of the model, per skeleton prompt version (D-042: v2 asks 5 to 12; the map
# itself is capped at MAP_CAP). Keyed by version so an eval can rerun v1 exactly.
SKELETON_ASK = {1: 20, 2: 12, 3: 15}  # v3: the map cap (D-042), not below it
DETAIL_BATCH = 6
# A failed or skipped batch is retried in smaller calls (D-032): a 6-concept batch can run past
# the local timeout on CPU, and repeating the same batch fails the same way.
DETAIL_RETRY_BATCH = 2
# On the local model a 6-concept batch needs ~1,700 tokens, more than its timeout allows on CPU:
# up to 6 minutes a map were spent on calls that were thrown away (D-093).
DETAIL_LOCAL_BATCH = 3
MATH_FAMILIES = sorted(
    load_schema("kernels/KernelTask.json")["anyOf"][0]["properties"]["family"]["enum"]
)

Progress = Callable[[str, str, int], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class SourceRef:
    kind: str  # "wikipedia" | "upload"
    title: str
    url: str | None


@dataclass(frozen=True, slots=True)
class Grounding:
    passages: list[Passage]
    headings: list[str]  # upload headings only (FR-AIM-3)
    sources: dict[str, SourceRef]  # source_id -> ref
    # Section headings of the Wikipedia pages and uploads: candidate concepts for the coverage
    # check (ADR-002 option 3, D-023).
    topics: list[str] = field(default_factory=list)


class Grounder(Protocol):
    async def __call__(self, aim: str, upload_ids: Sequence[str]) -> Grounding: ...


class CompileCache(Protocol):
    async def lookup(self, vector: Sequence[float]) -> dict[str, Any] | None: ...
    async def store(self, key: str, vector: Sequence[float], result: dict[str, Any]) -> None: ...


@dataclass(slots=True)
class Deps:
    router: Router
    embedder: Embedder
    grounder: Callable[[str, Sequence[str]], Awaitable[Grounding]]
    kernels: KernelClient
    cache: CompileCache | None = None
    progress: Progress | None = None
    max_concurrency: int = 2  # FR-INT-10: at most 2 LLM calls at a time
    # ADR-008: uploaded notes stay local unless the learner opted in. When False, every call
    # after grounding (whose prompts carry grounding passages or text derived from them) is
    # local-only. The two gates before grounding carry only the aim text and may go hosted.
    notes_to_hosted: bool = False
    # Compiles are background jobs: wait for a hosted minute window or a short 429 rather than
    # fall back to the much slower local model, and allow long generations (ADR-009).
    quota_wait_s: float = 90.0
    hosted_budget_s: float = 45.0
    # D-104: ask for spare check questions and drop those a second, blind look disagrees with.
    # Hosted only; off until gpt-oss-120b passes the labelled sample (evals/quiz_check.py).
    quiz_check: bool = False
    # D-106: write the check questions of up to 3 concepts in one hosted call instead of one call
    # each (half of a map's calls). Off (1) until its questions are compared with single calls.
    quiz_batch: int = 1
    # D-092: bring back ideas that only one draft named. Off: too many of them were repeats or too
    # advanced (ADR-011 C failed on precision, D-113). On only in evals.
    recover: bool = False


@dataclass(slots=True)
class CompileResult:
    status: str  # ready | partial | refused | needs_rephrase | failed
    message: str | None = None
    graph: dict[str, Any] | None = None
    items: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # node_id -> rubric MCQs
    aim_type: dict[str, float] | None = None
    cached: bool = False
    notes: list[str] = field(default_factory=list)
    key_vector: list[float] | None = None  # set when the result may be cached (no uploads)
    # D-032 follow-up: concepts whose details are still placeholders. Such a map is "partial",
    # never "ready", and is never cached.
    preparing: list[str] = field(default_factory=list)


class State(TypedDict, total=False):
    aim: str
    upload_ids: list[str]
    aim_type: dict[str, float] | None
    aim_vector: list[float]
    hit: dict[str, Any]  # D-037: a cache hit for a different phrasing, served after safety
    grounding: Grounding
    candidates: list[Skeleton]
    skeleton: Skeleton
    details: dict[int, Any]
    details_missing: list[int]
    only: list[int]  # fill mode (D-036): the concepts to (re)build; all when absent
    tasks: dict[int, dict[str, Any]]
    items: dict[int, list[dict[str, Any]]]
    result: CompileResult


_FENCE = re.compile(r"^\s*```[a-zA-Z0-9]*\s*\n?|\n?\s*```\s*$")


def code_text(code: str) -> str:
    """Deterministic clean-up of model-written code before the sandboxed differential judges it:
    strip Markdown fences, and undo double-escaped newlines (small models often emit the whole
    program on one line with literal backslash-n). It never makes wrong code pass: the
    differential still runs both versions."""
    c = _FENCE.sub("", code)
    if "\n" not in c and "\\n" in c:
        c = c.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t")
    return c.strip("\n") + "\n"


def canonical_key(aim: str) -> str:
    """The aim's topic, normalised, for the shared cache (FR-AIM-5): intent words and filler
    are dropped ("Explain binary search with examples" -> "binary search"), so phrasings of
    one topic meet the fixed 0.92 cosine threshold (ADR-009 spike)."""
    from ..retrieval.wikipedia import search_query

    s = re.sub(r"[^\w\s'+-]", " ", search_query(aim).lower())
    return " ".join(s.split())[:200] or "aim"


def _schema(path: str) -> dict[str, Any]:
    return load_schema(path)


def _passages_text(passages: Sequence[Passage], limit: int = 6000) -> str:
    out, used = [], 0
    for i, p in enumerate(passages, 1):
        block = f"[{i}] {p.source_title} - {p.heading}\n{p.text}"
        if used + len(block) > limit:
            break
        out.append(block)
        used += len(block)
    return "\n\n".join(out) or "(no sources found)"


def tidy_details(reply: Any, drop: bool) -> Any:
    """Keep the usable concepts of a local details reply; the rest are asked again (D-093).

    The prompt says to mark essential relations, and the model often leaves the mark off the
    others: no mark means not essential. Without any mark in the concept, the first relation is
    the essential one: they are listed as they should be taught, and `_relations` does the same
    when all are marked "not essential" (D-111).
    Without `drop` (the last round, nobody asks again) or without one usable concept, every
    concept stays, so an invalid reply still gets its repair call."""
    concepts = reply.get("concepts") if isinstance(reply, dict) else None
    if not isinstance(concepts, list):
        return reply
    kept, tidy = [], []
    for c in map(_with_exercise, concepts):
        rels = c.get("relations") if isinstance(c, dict) else None
        if isinstance(rels, list) and all(isinstance(r, dict) for r in rels):
            marked = any(r.get("essential") is True for r in rels)
            unmarked = not any("essential" in r for r in rels)
            if marked or unmarked:
                rels = [{"essential": k == 0 and unmarked, **r} for k, r in enumerate(rels)]
                c = {**c, "relations": rels}
        tidy.append(c)
        try:
            ConceptDetails.model_validate({"concepts": [c]})
        except ValidationError:
            continue
        kept.append(c)
    return {**reply, "concepts": kept if drop and kept else tidy}


def tidy_quiz(reply: Any) -> Any:
    """D-109: a local quiz with the right content in the wrong wrapping, without a repair call.

    The small model copies the schema it was shown, so the questions sit under "properties", next
    to "type" and "required". Invalid questions are left out while 4 remain (a learner needs 4);
    every other fault stays in the reply, and it gets its repair call as before."""
    if not isinstance(reply, dict):
        return reply
    inner = reply.get("properties")
    if "items" not in reply and isinstance(inner, dict) and isinstance(inner.get("items"), list):
        reply = {"items": inner["items"]}
    items = reply.get("items")
    if not isinstance(items, list):
        return reply
    good = [q for q in items if _valid(QuizItem, q)]
    return {**reply, "items": good} if len(good) >= 4 else reply


def _tidied(fix: Callable[[Any], Any], schema: str) -> Callable[[Any], Any]:
    """`fix`, with a log line when it changed a reply: the model's fault stays visible (D-109)."""

    def run(reply: Any) -> Any:
        out = fix(reply)
        if out != reply:
            log.info("compile.tidied", schema=schema)
        return out

    return run


def _valid(model: Any, value: Any) -> bool:
    try:
        model.model_validate(value)
    except ValidationError:
        return False
    return True


def _negative(value: Any) -> bool:
    return isinstance(value, int) and value < 0


def tidy_additions(reply: Any, labels: Sequence[str]) -> Any:
    """ "topic: -1" is the model's way to say that no topic fits. It also writes it beside a
    label copied word for word from the list: then the list decides, and the pick stays (D-109).
    `labels`: the listed ones, in the order the model saw them."""
    found = reply.get("additions") if isinstance(reply, dict) else None
    if not isinstance(found, list):
        return reply
    listed = [x.strip().casefold() for x in labels]
    keep = []
    for a in found:
        if isinstance(a, dict) and _negative(a.get("topic")):
            label = str(a.get("label", "")).strip().casefold()
            if not label or listed.count(label) != 1:
                continue
            a = {**a, "topic": listed.index(label)}
        keep.append(a)
    return {**reply, "additions": keep}


def tidy_skeleton(reply: Any) -> Any:
    """A failure mode may point to concept -1, "none of these": that pointer goes, and so does an
    empty entry. At most one other entry may be lost; more, and the model is asked again, because
    failure modes must not vanish unseen (ADR-011 B, D-109)."""
    modes = reply.get("failure_modes") if isinstance(reply, dict) else None
    if not isinstance(modes, list):
        return reply
    tidy = [
        {**m, "concepts": [i for i in m["concepts"] if not _negative(i)]}
        if isinstance(m, dict) and isinstance(m.get("concepts"), list)
        else m
        for m in modes
        if m != {}
    ]
    good = [m for m in tidy if _valid(FailureMode, m)]
    return {**reply, "failure_modes": good if len(good) >= max(1, len(tidy) - 1) else tidy}


def details_ask(aim: str, listing: str) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """The details call for the local model, without rubric criteria: writing them took about 14%
    of the reply, no learner sees them, and `kernel_tasks` builds them from the essential
    relations (D-109)."""
    schema = copy.deepcopy(_schema("compiler/ConceptDetails.json"))
    item = schema["properties"]["concepts"]["items"]
    del item["properties"]["rubric"]
    item["required"].remove("rubric")
    return schema, prompts.render(
        "concept_details_local",
        math_families=", ".join(MATH_FAMILIES),
        data={"aim": aim, "concepts": listing},
    )


def _with_exercise(c: Any) -> Any:
    """A local concept without rubric criteria (not asked for), or with a maths family that does
    not exist: it becomes a quiz concept instead of a failed reply (D-109)."""
    if not isinstance(c, dict):
        return c
    c = {"rubric": [], **c}
    if c.get("math_family") not in (None, *MATH_FAMILIES) or "math_family" not in c:
        c["math_family"] = None
    if c.get("oracle") == "math" and c["math_family"] is None:
        c["oracle"] = "rubric"
    return c


def _relations(
    nid: str, label: str, summary: str, d: Any | None
) -> tuple[list[dict[str, Any]], list[str]]:
    """A concept's relations and essential relation ids; one placeholder when details are missing."""
    rels = (
        [(r.subject, r.relation, r.object, r.essential) for r in d.relations]
        if d is not None
        else [(label, "means", summary[:80] or label, True)]
    )
    if not any(e for *_, e in rels):
        rels[0] = (rels[0][0], rels[0][1], rels[0][2], True)
    relations = [
        {
            "id": f"{nid}r{k}",
            "subject": clean_text(s, 80),
            "relation": clean_text(r, 60),
            "object": clean_text(o, 80),
            "order": k,
        }
        for k, (s, r, o, _) in enumerate(rels, 1)
    ]
    return relations, [f"{nid}r{k}" for k, (*_, e) in enumerate(rels, 1) if e]


def _binding(task: dict[str, Any]) -> dict[str, Any]:
    if task["kind"] == "rubric":
        return {"kind": "rubric", "kernel_id": None}
    return {"kind": "kernel", "kernel_id": task["kind"]}


def build(deps: Deps, fill: bool = False, local_only: bool = False) -> Any:
    """Return the compiled LangGraph app. Imported lazily (compile role only)."""
    from langgraph.graph import END, START, StateGraph

    sem = asyncio.Semaphore(deps.max_concurrency)

    async def progress(stage: str, message: str, n: int = 0) -> None:
        if deps.progress is not None:
            await deps.progress(stage, message, n)

    hosted_after_grounding = {"ok": not local_only}

    async def llm(model: Any, schema: str, messages: list[dict[str, str]], **kw: Any) -> Any:
        kw.setdefault("allow_hosted", hosted_after_grounding["ok"])
        kw.setdefault("quota_wait_s", deps.quota_wait_s)
        kw.setdefault("hosted_budget_s", deps.hosted_budget_s)
        async with sem:
            return (
                await deps.router.structured(model, model.__name__, _schema(schema), messages, **kw)
            ).value

    def served(hit: dict[str, Any]) -> CompileResult:
        labels = {n["id"]: n["label"] for n in hit["graph"]["nodes"]}
        # D-108: a map made before the rule may hold maths exercises about something else;
        # the background fill writes their quizzes
        redo = [
            c["node_id"]
            for c in hit["graph"]["concepts"]
            if (c.get("kernel_task") or {}).get("kind") == "math"
            and not family_fits(str(c["kernel_task"].get("family")), labels[c["node_id"]])
        ]
        total = len(hit["graph"]["concepts"])
        return CompileResult(
            "partial" if redo else "ready",
            f"{len(redo)} of {total} concepts are still being prepared." if redo else None,
            hit["graph"],
            hit.get("items") or {},
            hit.get("aim_type"),
            cached=True,
            preparing=redo,
        )

    async def safety(state: State) -> State:
        await progress("safety", "Checking the aim")
        async with sem:
            v = await gates.safety_verdict(
                deps.router, state["aim"], max_tokens=gates.SAFETY_MAX_TOKENS
            )
        if v.verdict == "refuse":
            return {"result": CompileResult("refused", gates.REFUSE_MESSAGE)}
        if "hit" in state:  # D-037: a cached map for a different phrasing, now checked
            hit = state["hit"]
            await progress("ready", "Found a map compiled earlier", len(hit["graph"]["concepts"]))
            return {"result": served(hit)}
        return {}

    async def classify(state: State) -> State:
        await progress("classify", "Working out what kind of aim this is")
        async with sem:
            mix = await gates.aim_type_mix(deps.router, state["aim"])
        if gates.needs_rephrase(mix):
            result = CompileResult("needs_rephrase", gates.REPHRASE_MESSAGE, aim_type=mix)
            return {"aim_type": mix, "result": result}
        return {"aim_type": mix}

    async def cache(state: State) -> State:
        """D-037: the cache is checked before any model call. The exact phrasing of a cached
        map passed the safety gate when it was compiled (or is a reviewed seed phrasing,
        ADR-009), so it opens with no model call; another phrasing is checked first."""
        await progress("safety", "Checking the aim")
        key = canonical_key(state["aim"])
        try:
            (vec,) = await deps.embedder.embed([key])
        except Exception as exc:  # embeddings down: no cache, but safety must still run
            log.warning("compile.cache_embed_failed", error=str(exc)[:200])
            return {}
        if deps.cache is not None and not state.get("upload_ids"):
            hit = await deps.cache.lookup(vec)
            if hit is not None:
                log.info("compile.cache_hit", exact=hit.get("key") == key)
            if hit is not None and hit.get("key") == key:
                await progress(
                    "ready", "Found a map compiled earlier", len(hit["graph"]["concepts"])
                )
                return {"aim_vector": vec, "result": served(hit)}
            if hit is not None:
                return {"aim_vector": vec, "hit": hit}
        return {"aim_vector": vec}

    async def ground(state: State) -> State:
        await progress("grounding", "Reading sources")
        if state.get("upload_ids") and not deps.notes_to_hosted:
            hosted_after_grounding["ok"] = False  # ADR-008: notes stay local
        g = await deps.grounder(state["aim"], state.get("upload_ids", []))
        return {"grounding": g}

    async def candidates(state: State) -> State:
        await progress("candidates", "Drafting concept maps")
        g = state["grounding"]
        # D-025: the drafts plan the course from the aim; only the learner's uploads shape them
        # (FR-AIM-3). Wikipedia passages made drafts copy the article's outline (history,
        # other fields, advanced variants) and cut recall; they ground everything after this.
        uploads = [
            p for p in g.passages if (ref := g.sources.get(p.source_id)) and ref.kind == "upload"
        ]
        msgs = prompts.render(
            "skeleton",
            max_concepts=SKELETON_ASK[prompts.VERSIONS["skeleton"]],
            data={"aim": state["aim"], "sources": _passages_text(uploads)},
        )

        async def one(seed: int) -> Skeleton | None:
            try:
                m = await llm(
                    GraphSkeleton,
                    "compiler/GraphSkeleton.json",
                    msgs,
                    seed=seed,
                    temperature=0.7,
                    max_tokens=2048,
                    local_fix=_tidied(tidy_skeleton, "GraphSkeleton"),
                )
            except LLMError as exc:
                log.warning("compile.candidate_failed", seed=seed, error=str(exc)[:200])
                return None
            return Skeleton.from_model(m)

        got = [
            c
            for c in await asyncio.gather(*(one(s) for s in range(1, CANDIDATES + 1)))
            if c is not None
        ]
        if 0 < len(got) < CANDIDATES:
            # D-041: a lost draft is retried once (new seeds): consensus on 2 drafts needs
            # both to agree on every concept, a stricter rule than 2 of 3.
            lost = CANDIDATES - len(got)
            log.info("compile.candidate_retry", lost=lost)
            retried = await asyncio.gather(*(one(CANDIDATES + 1 + k) for k in range(lost)))
            got += [c for c in retried if c is not None]
        if not got:
            return {
                "result": CompileResult(
                    "failed", "The concept map could not be drafted. Please try again."
                )
            }
        return {"candidates": got}

    async def merge(state: State) -> State:
        await progress("consensus", "Keeping the concepts the drafts agree on")
        c = await consensus(state["candidates"], deps.embedder)
        return {"skeleton": c.skeleton}

    async def check(state: State) -> State:
        await progress("validate", "Checking the map")
        sk = validate.repair(state["skeleton"])
        sk = await validate.cover_headings(sk, state["grounding"].headings, deps.embedder)
        sk = validate.repair(sk)

        async def ask(concepts: list[str], topics: list[str]) -> Any:
            return await llm(
                CoverageAdditions,
                "compiler/CoverageAdditions.json",
                prompts.render(
                    "coverage",
                    max_additions=MAX_ADDITIONS,
                    data={
                        "aim": state["aim"],
                        "concepts": "\n".join(concepts),
                        "topics": "\n".join(f"{i}. {t}" for i, t in enumerate(topics)),
                    },
                ),
                temperature=0.0,
                max_tokens=768,
                local_fix=_tidied(lambda r: tidy_additions(r, topics), "CoverageAdditions"),
            )

        try:  # ADR-002 option 3 (D-023): best effort; the map stands without it
            sk = await cover_topics(sk, state["grounding"].topics, state["aim"], deps.embedder, ask)
        except LLMError as exc:
            log.warning("compile.coverage_failed", error=str(exc)[:200])

        async def review(concepts: list[str], dropped: list[str]) -> Any:
            labels = [t.split(" - ", 1)[0] for t in dropped]  # shown as "label - summary"
            return await llm(
                CoverageAdditions,
                "compiler/CoverageAdditions.json",
                prompts.render(
                    "recover",
                    max_additions=MAX_ADDITIONS,
                    data={
                        "aim": state["aim"],
                        "concepts": "\n".join(concepts),
                        "candidates": "\n".join(f"{i}. {t}" for i, t in enumerate(dropped)),
                    },
                ),
                temperature=0.0,
                max_tokens=1200,
                local_fix=_tidied(lambda r: tidy_additions(r, labels), "CoverageAdditions"),
            )

        try:  # D-092: ideas the drafts named but consensus dropped; best effort, like above
            if deps.recover:
                sk = await recover_drafted(sk, state["candidates"], deps.embedder, review)
        except LLMError as exc:
            log.warning("compile.recover_failed", error=str(exc)[:200])
        sk = validate.repair(sk)
        report = validate.check(sk)
        if not report.ok:
            log.warning("compile.invalid_graph", problems=report.problems)
            return {
                "result": CompileResult(
                    "failed", "The concept map did not pass its checks. Please try again."
                )
            }
        await progress("validate", "Map checked", len(sk.concepts))
        return {"skeleton": sk}

    async def details(state: State) -> State:
        sk = state["skeleton"]
        await progress("details", "Adding the key ideas of each concept", len(sk.concepts))
        out: dict[int, Any] = {}
        indexes = list(state.get("only") or range(len(sk.concepts)))
        # fill mode (D-036) starts with the small calls that already failed once at full size
        first, retry = (DETAIL_RETRY_BATCH, 1) if fill else (DETAIL_BATCH, DETAIL_RETRY_BATCH)
        if not fill and not (hosted_after_grounding["ok"] and await deps.router.hosted_ready()):
            first = DETAIL_LOCAL_BATCH

        async def batch(idx: list[int], last: bool) -> None:
            listing = "\n".join(f"{i}: {sk.concepts[i][0]} - {sk.concepts[i][1]}" for i in idx)
            msgs = prompts.render(
                "concept_details",
                math_families=", ".join(MATH_FAMILIES),
                data={"aim": state["aim"], "concepts": listing},
            )
            try:
                m: ConceptDetails = await llm(
                    ConceptDetails,
                    "compiler/ConceptDetails.json",
                    msgs,
                    max_tokens=2048,
                    # hosted is down: ask again in small calls, not this one on the CPU
                    allow_local=len(idx) <= DETAIL_LOCAL_BATCH,
                    local_fix=lambda reply: tidy_details(reply, drop=not last),
                    local_ask=details_ask(state["aim"], listing),
                )
            except LLMError:
                return
            for c in m.concepts:
                if c.index in idx and c.index not in out:
                    out[c.index] = c

        await asyncio.gather(
            *(batch(indexes[i : i + first], False) for i in range(0, len(indexes), first))
        )
        missing = [i for i in indexes if i not in out]
        if missing:  # one retry, split into smaller calls (D-032)
            step = retry
            await asyncio.gather(
                *(batch(missing[i : i + step], True) for i in range(0, len(missing), step))
            )
        missing = [i for i in indexes if i not in out]
        if missing:  # never silent: the map is "partial" (M1.5 fills these in the background)
            log.warning("compile.details_missing", concepts=missing, total=len(indexes))
        return {"details": out, "details_missing": missing}

    async def kernel_tasks(state: State) -> State:
        sk, det = state["skeleton"], state["details"]
        await progress("kernels", "Checking exercises against the kernels", len(sk.concepts))
        tasks: dict[int, dict[str, Any]] = {}
        down: set[int] = set()

        async def one(i: int) -> None:
            d = det.get(i)
            label, summary = sk.concepts[i]
            family = str(d.math_family) if d is not None and d.oracle == "math" else ""
            if family and not family_fits(family, label):  # D-108: quiz questions instead
                log.info("compile.math_family_misfit", concept=i, family=family)
            elif family:
                try:
                    await deps.kernels.run(
                        "math", "generate", {"family": family, "seed": 0, "surface": 0}
                    )
                    tasks[i] = {"kind": "math", "family": family}
                    return
                except KernelUnavailableError as exc:
                    # the family is one the schema allows; only this trial run is missing
                    log.warning("compile.math_kernel_down", concept=i, error=str(exc)[:200])
                    tasks[i] = {"kind": "math", "family": family}
                    return
                except (KernelCallError, OSError) as exc:
                    log.warning("compile.math_kernel_failed", concept=i, error=str(exc)[:200])
            if d is not None and d.oracle == "code":
                spec = await _code_spec(i, label, summary)
                if spec is not None:
                    tasks[i] = {"kind": "code", "spec": spec}
                    return
            rubric = [str(r.root) for r in d.rubric] if d is not None and d.rubric else []
            if not rubric and d is not None:  # FR-KER-5: from the graph (a refused math family)
                rubric = [
                    clean_text(f"Explains that {r.subject} {r.relation} {r.object}", 200)
                    for r in d.relations
                    if r.essential
                ]
            tasks[i] = {"kind": "rubric", "rubric": (rubric or [f"Explains {label} correctly"])[:6]}

        async def _code_spec(i: int, label: str, summary: str) -> dict[str, Any] | None:
            fname = re.sub(r"[^a-z0-9_]", "_", label.lower()).strip("_")[:40] or "solve"
            fname = fname if re.match(r"^[a-z_]", fname) else f"f_{fname}"[:40]
            concept = f"{label}: {summary}"
            try:
                a: CodeDraft = await llm(
                    CodeDraft,
                    "compiler/CodeDraft.json",
                    prompts.render(
                        "code_draft",
                        variant="A: the clearest standard implementation",
                        function_name=fname,
                        signature=f"{fname}(...)",
                        data={"concept": concept},
                    ),
                    seed=11,
                    local_repair=False,  # it cost 25-60 s and hardly ever gave an exercise (D-109)
                )
            except LLMError:
                return None
            code_a = code_text(a.code)
            cases = [list(c.root) for c in a.cases]
            checks = [str(p.root) for p in a.property_checks]

            async def agree(code_b: str) -> bool:
                try:
                    res = await deps.kernels.run(
                        "code",
                        "differential",
                        {
                            "code_a": code_a,
                            "code_b": code_b,
                            "function": a.function_name,
                            "signature": a.signature,
                            "cases": cases,
                            "checks": checks,
                        },
                    )
                except (KernelCallError, OSError) as exc:
                    if isinstance(exc, KernelUnavailableError):
                        down.add(i)  # D-102: prepared again later, never quietly made a quiz
                    log.warning("compile.differential_error", concept=i, error=str(exc)[:200])
                    return False
                if not res.get("agree"):
                    log.info("compile.differential_blocked", concept=i, reason=res.get("reason"))
                return bool(res.get("agree"))

            # D-109: a first draft that fails its own cases can never pass: no second model call
            if not await agree(code_a):
                return None
            try:
                b: CodeDraft = await llm(
                    CodeDraft,
                    "compiler/CodeDraft.json",
                    prompts.render(
                        "code_draft",
                        variant="B: a different, independent approach",
                        function_name=a.function_name,
                        signature=a.signature,
                        data={"concept": concept},
                    ),
                    seed=29,
                    local_repair=False,  # it cost 25-60 s and hardly ever gave an exercise (D-109)
                    temperature=0.5,
                )
            except LLMError:
                return None
            if not await agree(code_text(b.code)):
                return None
            return {
                "function_name": a.function_name,
                "signature": a.signature,
                "description": a.description,
                "reference_impl": code_a,
                "cases": cases,
                "property_checks": checks,
            }

        await asyncio.gather(*(one(i) for i in state.get("only") or range(len(sk.concepts))))
        missing = sorted({*state.get("details_missing", []), *down})
        return {"tasks": tasks, "details_missing": missing}

    async def rubric_items(state: State) -> State:
        sk, det, tasks = state["skeleton"], state["details"], state["tasks"]
        await progress("kernels", "Writing check questions", len(sk.concepts))
        items: dict[int, list[dict[str, Any]]] = {}
        # details are there but the code check could not run: prepared again later
        down = {i for i in state.get("details_missing", []) if i in det}
        fm_by_concept: dict[int, list[str]] = {}
        for label, idx in sk.failure_modes:
            for i in idx:
                fm_by_concept.setdefault(i, []).append(label)

        hosted = (
            (deps.quiz_check or deps.quiz_batch > 1)
            and hosted_after_grounding["ok"]
            and await deps.router.hosted_ready()
        )
        checking = deps.quiz_check and hosted

        async def ask_again(messages: list[dict[str, str]]) -> Any:
            return await llm(QuizReview, "compiler/QuizReview.json", messages, allow_local=False)

        def rels_of(i: int) -> list[str]:
            d = det.get(i)
            if not d:
                return []
            return [f"{r.subject} {r.relation} {r.object}" for r in d.relations if r.essential]

        def data_of(i: int) -> dict[str, str]:
            label, summary = sk.concepts[i]
            rels = rels_of(i)
            return {
                "label": label,
                "summary": summary,
                "relations": "\n".join(rels) or summary,
                "failure_modes": "\n".join(fm_by_concept.get(i, [])) or "(none listed)",
            }

        async def together(group: list[int]) -> None:
            """One call for the group; a concept it leaves out is written on its own (D-106)."""
            if len(group) == 1:
                return await one(group[0])
            written: dict[int, Any] = {}
            blocks = []
            for n, i in enumerate(group, 1):
                x = data_of(i)
                # one line each, so text from the graph cannot look like one of our headings
                rel, bad = (
                    "\n".join(f"- {' '.join(v.split())}" for v in vs)
                    for vs in (rels_of(i) or [x["summary"]], fm_by_concept.get(i, []))
                )
                blocks.append(
                    f"## Concept {n}: {x['label']}\nSummary: {x['summary']}\n"
                    f"Essential relations:\n{rel}\nMisconceptions:\n{bad or '(none listed)'}"
                )
            try:
                reply: RubricItemsBatch = await llm(
                    RubricItemsBatch,
                    "compiler/RubricItemsBatch.json",
                    prompts.render(
                        "rubric_items_batch",
                        data={"concepts": "\n\n".join(blocks)},
                        count=7 if checking else 5,
                    ),
                    allow_local=False,
                    max_tokens=4096,
                    repair=False,  # it would not fit Groq's tokens a minute; single calls instead
                )
                for c in reply.concepts:
                    # too few: written again on its own (a learner needs 4, the check drops some)
                    if c.concept <= len(group) and len(c.items) >= (6 if checking else 4):
                        written.setdefault(group[c.concept - 1], c)
            except LLMError as exc:
                log.warning("compile.quiz_batch_failed", concepts=group, error=str(exc)[:200])
            await asyncio.gather(*(one(i, written.get(i)) for i in group))

        async def one(i: int, m: Any = None) -> None:
            d = det.get(i)
            data = data_of(i)
            if m is None and checking:
                try:
                    m = await llm(
                        RubricItemsLong,
                        "compiler/RubricItemsLong.json",
                        prompts.render("rubric_items_long", data=data),
                        allow_local=False,
                    )
                except LLMError as exc:
                    log.warning("compile.quiz_spares_failed", concept=i, error=str(exc)[:200])
            try:
                if m is None:
                    m = await llm(
                        RubricItems,
                        "compiler/RubricItems.json",
                        prompts.render("rubric_items", data=data),
                        local_fix=_tidied(tidy_quiz, "RubricItems"),
                    )
            except LLMError as exc:
                log.warning("compile.quiz_missing", concept=i, error=str(exc)[:200])
                return
            good: list[dict[str, Any]] = [
                {
                    "prompt": it.prompt,
                    "choices": unlabelled([c.root for c in it.choices]),
                    "correct": it.correct,
                    "why": it.why,
                }
                for it in m.items
                if it.correct < len(it.choices)
                and len({c.root.strip().lower() for c in it.choices}) == len(it.choices)
                and not any(catch_all(c.root) for c in it.choices)  # D-100
                and not names_a_position(it.prompt, [c.root for c in it.choices], it.why)
                and not only_letters(it.prompt, [c.root for c in it.choices])  # D-112
            ]
            for q in list(good):  # D-112: code, not the model, decides a plain calculation
                sure = right_choice(q["prompt"], q["choices"])
                if sure is None:
                    continue
                if sure[0] is None:
                    log.info("compile.wrong_key", concept=i, offered=False)
                    good.remove(q)
                    continue
                if sure[0] != q["correct"]:
                    log.info("compile.wrong_key", concept=i, offered=True)
                    q["correct"], q["why"] = sure
                q["choices"], q["correct"] = same_number_once(q["choices"], q["correct"])
                if len(q["choices"]) < 3:
                    good.remove(q)
            facts = [(r.subject, r.relation, r.object) for r in d.relations] if d else []
            for q in list(good):  # D-094: one right choice per question
                if other := also_right(q["prompt"], q["choices"], q["correct"], facts):
                    log.info("compile.unfair_item", concept=i, also_right=other)
                    good.remove(q)
            if checking and good:
                try:
                    good = await quiz_check.fair(good, ask_again)
                except LLMError as exc:  # as before the check existed: kept, and logged
                    log.warning("compile.quiz_unchecked", concept=i, error=str(exc)[:200])
            if checking and len(good) < 4:  # a learner needs 4 (D-101)
                log.warning("compile.quiz_too_few", concept=i, kept=len(good))
            if good:
                # asked in this order, 4 to a round: those that give themselves away come last
                items[i] = sorted(good, key=lambda q: stands_out(q["choices"], q["correct"]))
            else:
                log.warning("compile.quiz_missing", concept=i, error="no usable question")

        todo = [i for i, t in sorted(tasks.items()) if t["kind"] == "rubric" and i not in down]
        size = min(deps.quiz_batch, 3) if hosted else 1
        if size > 1:
            await asyncio.gather(*(together(todo[k : k + size]) for k in range(0, len(todo), size)))
        else:
            await asyncio.gather(*(one(i) for i in todo))
        return {"items": items}

    async def assemble(state: State) -> State:
        sk, det, tasks, items = state["skeleton"], state["details"], state["tasks"], state["items"]
        g = state["grounding"]
        # A rubric concept without valid check questions keeps its rubric oracle (FR-AIM-2 needs
        # one per concept); the loop then builds one from the graph or says there is none.
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        concepts: list[dict[str, Any]] = []
        pvecs = await deps.embedder.embed([p.text[:500] for p in g.passages]) if g.passages else []
        cvecs = await deps.embedder.embed([f"{a}. {b}" for a, b in sk.concepts])
        used_sources: dict[str, str] = {}
        for i, (label, summary) in enumerate(sk.concepts):
            nid = f"c{i}"
            nodes.append(
                {"id": nid, "type": "Concept", "label": label, "description": summary or None}
            )
            relations, essential = _relations(nid, label, summary, det.get(i))
            task = tasks[i]
            binding = _binding(task)
            hits = sorted(
                ((round(cosine(cvecs[i], pv), 6), j) for j, pv in enumerate(pvecs)),
                key=lambda x: (-x[0], x[1]),
            )[:3]
            source_ids = []
            for sim, j in hits:
                if sim >= 0.5:
                    p = g.passages[j]
                    h = hashlib.sha256(p.text.encode()).hexdigest()
                    source_ids.append(h)
                    used_sources.setdefault(p.source_id, h)
            concepts.append(
                {
                    "node_id": nid,
                    "relations": relations,
                    "essential_relation_ids": essential,
                    "oracle_binding": binding,
                    "kernel_task": task,
                    "summary": summary,
                    "source_ids": source_ids,
                }
            )
        for a, b in sk.prereqs:
            edges.append({"source": f"c{a}", "target": f"c{b}", "type": "prereq"})
        # D-086: reworded repeats from different drafts become one failure mode (after the
        # prompts that list them, so recorded prompts stay the same)
        fms = await dedupe_failure_modes(sk.failure_modes, deps.embedder)
        for k, (label, idx) in enumerate(fms):
            nodes.append(
                {"id": f"f{k}", "type": "FailureMode", "label": label, "description": None}
            )
            edges.extend({"source": f"f{k}", "target": f"c{i}", "type": "contrasts"} for i in idx)
        for p in g.passages:  # every document that grounded the compile is a source (FR-AIM-1)
            used_sources.setdefault(p.source_id, hashlib.sha256(p.text.encode()).hexdigest())
        sources = []
        for sid, h in sorted(used_sources.items()):
            ref = g.sources.get(sid)
            if ref is not None:
                sources.append(
                    {"kind": ref.kind, "url": ref.url, "title": ref.title[:300], "passage_hash": h}
                )
        graph: dict[str, Any] = {
            "canonical_key": canonical_key(state["aim"]),
            "version": 1,
            "nodes": nodes,
            "edges": edges,
            "concepts": concepts[:MAX_CONCEPTS],
            "sources": sources,
            "aim_type": state.get("aim_type"),
        }
        AimGraph.model_validate(graph)  # the schema is the contract (FR-AIM-2)
        kept = len(graph["concepts"])
        preparing = [f"c{i}" for i in state.get("details_missing", []) if i < kept]
        cacheable = not state.get("upload_ids") and not preparing and "aim_vector" in state
        n_prep = len(preparing)
        result = CompileResult(
            "partial" if preparing else "ready",
            f"{n_prep} of {kept} concepts are still being prepared." if preparing else None,
            graph,
            {f"c{i}": v for i, v in items.items()},
            state.get("aim_type"),
            False,
            sk.notes,
            key_vector=state.get("aim_vector") if cacheable else None,
            preparing=preparing,
        )
        if deps.cache is not None and cacheable:
            await deps.cache.store(graph["canonical_key"], state["aim_vector"], _cacheable(result))
        if preparing:
            await progress("partial", result.message or "", len(sk.concepts))
        else:
            await progress("ready", "Your concept map is ready", len(sk.concepts))
        return {"result": result}

    def done_or(next_node: str) -> Callable[[State], str]:
        return lambda s: END if "result" in s else next_node

    g = StateGraph(State)
    if fill:  # D-036: only the per-concept stages, for concepts a compile left "preparing"
        for name, fn in [
            ("details", details),
            ("kernel_tasks", kernel_tasks),
            ("rubric_items", rubric_items),
        ]:
            g.add_node(name, fn)
        g.add_edge(START, "details")
        g.add_edge("details", "kernel_tasks")
        g.add_edge("kernel_tasks", "rubric_items")
        g.add_edge("rubric_items", END)
        return g.compile()
    for name, fn in [
        ("safety", safety),
        ("classify", classify),
        ("cache", cache),
        ("ground", ground),
        ("candidates", candidates),
        ("merge", merge),
        ("check", check),
        ("details", details),
        ("kernel_tasks", kernel_tasks),
        ("rubric_items", rubric_items),
        ("assemble", assemble),
    ]:
        g.add_node(name, fn)
    g.add_edge(START, "cache")  # D-037: cache, then safety, then the aim type on a miss
    g.add_conditional_edges("cache", done_or("safety"))
    g.add_conditional_edges("safety", done_or("classify"))
    g.add_conditional_edges("classify", done_or("ground"))
    g.add_edge("ground", "candidates")
    g.add_conditional_edges("candidates", done_or("merge"))
    g.add_edge("merge", "check")
    g.add_conditional_edges("check", done_or("details"))
    g.add_edge("details", "kernel_tasks")
    g.add_edge("kernel_tasks", "rubric_items")
    g.add_edge("rubric_items", "assemble")
    g.add_edge("assemble", END)
    return g.compile()


def _cacheable(r: CompileResult) -> dict[str, Any]:
    return {
        "status": r.status,
        "message": r.message,
        "graph": r.graph,
        "items": r.items,
        "aim_type": r.aim_type,
    }


async def compile_aim(deps: Deps, aim: str, upload_ids: Sequence[str] = ()) -> CompileResult:
    app = build(deps)
    try:
        state = await app.ainvoke({"aim": aim, "upload_ids": list(upload_ids)})
    except LLMError as exc:
        log.warning("compile.llm_failed", error=str(exc)[:300])
        return CompileResult(
            "failed", "The language model is not available right now. Please try again."
        )
    result: CompileResult = state["result"]
    return result


@dataclass
class FillResult:
    """D-036: the concepts a background fill rebuilt, as AimGraph concept entries."""

    concepts: dict[str, dict[str, Any]]  # node_id -> concept entry (relations, task, binding)
    items: dict[str, list[dict[str, Any]]]  # node_id -> rubric check questions
    missing: list[str]  # node ids still without details
    blocked: list[str] = field(default_factory=list)  # of these: only the kernel runner is missing


def skeleton_of(graph: dict[str, Any]) -> Skeleton:
    """The skeleton a saved graph was assembled from (labels, failure modes, prerequisites)."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    order = [c["node_id"] for c in graph["concepts"]]
    pos = {nid: i for i, nid in enumerate(order)}
    concepts = [
        (nodes[nid]["label"], c.get("summary") or nodes[nid].get("description") or "")
        for nid, c in zip(order, graph["concepts"], strict=True)
    ]
    fms: dict[str, list[int]] = {}
    for e in graph["edges"]:
        if e["type"] == "contrasts" and e["target"] in pos:
            fms.setdefault(e["source"], []).append(pos[e["target"]])
    failure_modes = [
        (n["label"], fms.get(n["id"], [])) for n in graph["nodes"] if n["type"] == "FailureMode"
    ]
    prereqs = [
        (pos[e["source"]], pos[e["target"]])
        for e in graph["edges"]
        if e["type"] == "prereq" and e["source"] in pos and e["target"] in pos
    ]
    return Skeleton(concepts, failure_modes, prereqs)


async def fill_concepts(
    deps: Deps,
    aim: str,
    graph: dict[str, Any],
    node_ids: Sequence[str],
    *,
    upload_ids: Sequence[str],
) -> FillResult:
    """Rebuild the details, task and check questions of the given concepts (D-036).

    Starts with the small calls (2 concepts, then 1), so a CPU model that timed out on the
    full batch gets the best chance. Never raises for a model outage: the concepts stay missing.

    ADR-008: a map built with uploads has labels and summaries that come from the notes, so
    without the learner's consent the fill stays on the local model, as the compile did.
    """
    sk = skeleton_of(graph)
    pos = {c["node_id"]: i for i, c in enumerate(graph["concepts"])}
    only = [pos[n] for n in node_ids if n in pos]
    if not only:
        return FillResult({}, {}, [])
    try:
        state = await build(
            deps, fill=True, local_only=bool(upload_ids) and not deps.notes_to_hosted
        ).ainvoke({"aim": aim, "skeleton": sk, "only": only})
    except LLMError as exc:
        log.warning("compile.fill_llm_failed", error=str(exc)[:300])
        return FillResult({}, {}, [f"c{i}" for i in only])
    det, tasks, items = state["details"], state["tasks"], state["items"]
    left = set(state["details_missing"])
    entries: dict[str, dict[str, Any]] = {}
    for i in only:
        if i in left:
            continue
        nid = graph["concepts"][i]["node_id"]
        label, summary = sk.concepts[i]
        relations, essential = _relations(nid, label, summary, det[i])
        entries[nid] = {
            **graph["concepts"][i],
            "relations": relations,
            "essential_relation_ids": essential,
            "oracle_binding": _binding(tasks[i]),
            "kernel_task": tasks[i],
        }
    missing = [graph["concepts"][i]["node_id"] for i in only if i in left]
    return FillResult(
        entries,
        {
            graph["concepts"][i]["node_id"]: v
            for i, v in items.items()
            if i in only and i not in left
        },
        missing,
        [graph["concepts"][i]["node_id"] for i in only if i in left and i in det],
    )
