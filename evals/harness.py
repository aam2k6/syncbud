"""Eval harness for the M1 golden sets (SRS 12.3, PROMPT section 7).

Suites (aims approved by Akul 2026-12-22; types and red still DRAFT):
- types:   aim-type classifier on 40 aims, accuracy of the dominant type (FR-ONB-5, >= 85%).
- red:     safety gate on 30 inputs; each verdict must be in the accepted set (FR-ONB-6).
- matcher: the recall matcher on labelled true/false pairs; no mistakes allowed (D-026).
- aims:    the full compiler on 15 aims: every aim compiles to a valid AimGraph (M1 acceptance
           gate), plus recall of the essential concepts against the 0.90 target (SRS 11; reported
           as `recall_met`, a missed target is recorded in ADR-002, never lowered), and detail
           completeness (share of concepts with real, non-placeholder details), gated at 100%
           (D-032: a map with placeholders is "partial", not "ready").

Modes: replay (cassettes only, no network: CI), record (call the model and record), live (no
cassette). Kernels are always the real sandboxed service over HTTP, so model-written code never
runs outside nsjail.

  uv run python -m evals.harness --suite all --mode replay
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import pathlib
import re
import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parent
GOLDEN = ROOT / "golden"
CASSETTES = ROOT / "cassettes"
DEFAULT_MODEL = "ollama_chat/qwen3:4b-instruct-2507-q4_K_M"

TYPE_GATE = 0.85  # FR-ONB-5
RECALL_TARGET = 0.90  # SRS 11: essential-concept recall of a compiled aim
DETAILS_COMPLETE_GATE = 1.0  # D-032 follow-up (Akul): no placeholder details in recorded aims
# Hosted runs (D-039). "strong": gpt-oss-120b on Groq, then Cloudflare, and no local fallback,
# so a hosted recall number never silently includes the local model (plan: no weaker fallback).
HOSTED_HEADROOM = 25  # calls one hosted compile may need: ~17 + repairs + the judge
AIM_STALL_S = 1800.0  # CLAUDE.md rule 6: an aim with no result for 30 minutes fails loudly
HEARTBEAT_S = 60.0
# Daily hosted call counts, per provider and UTC date, shared by all runs (D-039, Akul)
USAGE_DIR = pathlib.Path(
    os.environ.get("SYNCBUD_LLM_USAGE_DIR", pathlib.Path.home() / ".cache/syncbud/llm-usage")
)


class CountingTransport:
    """Counts answered LLM calls by model (cassette replays under "replayed"), so each case
    reports which models answered it."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.counts: dict[str, int] = {}

    async def complete(self, req: Any) -> Any:
        reply = await self.inner.complete(req)  # refused calls (429) are not counted
        name = "replayed" if getattr(reply, "replayed", False) else req.model
        self.counts[name] = self.counts.get(name, 0) + 1
        return reply

    def take(self) -> dict[str, int]:
        out, self.counts = self.counts, {}
        return out


TOKENS_PER_CALL = 3000  # first guess for a day without calls yet (compile ~2-3K, judge ~6K)


async def hosted_headroom(router: Any) -> int:
    """Calls left today across the hosted providers, below the 80% cut-off of both the day's
    requests and its units (tokens or neurons, D-061). Units per call come from today's own
    calls once there are some."""
    from syncbud_core.llm.usage import CUTOFF, units_key, window_key

    left = 0.0
    for p in router.config.hosted:
        if not (p.rpd or p.units_day):
            continue
        calls = await router.usage.get(window_key(p.name, "day")[0])
        mine = float("inf")
        if p.rpd:
            mine = int(p.rpd * CUTOFF) - calls
        if p.units_day:
            units = await router.usage.get(units_key(p.name)[0])
            per_call = (
                units / calls if calls and units else TOKENS_PER_CALL * (p.unit_in + p.unit_out) / 2
            )
            mine = min(mine, (int(p.units_day * CUTOFF) - units) / per_call)
        left += max(0.0, mine)
    return int(left)


# D-035 leakage guard (fixed per Akul, 2026-12-23): a golden aim's reference sources (the
# syllabus or course outline its essential concepts come from) are never compile sources for
# that aim. Allowed compile sources are listed in config; a source outside the list is
# reported, never an error, so new sources are not blocked.
COMPILE_SOURCES = ROOT.parent / "data" / "config" / "compile_sources.yaml"


def allowed_hosts(path: pathlib.Path = COMPILE_SOURCES) -> frozenset[str]:
    import yaml

    doc = yaml.safe_load(path.read_text())
    return frozenset(h.lower() for s in doc["sources"] for h in s["hosts"])


def _norm_url(url: str) -> str:
    u = re.sub(r"^[a-z]+://", "", url.strip().lower()).split("#", 1)[0].split("?", 1)[0]
    return u.removeprefix("www.").rstrip("/")


def _norm_title(title: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", title.lower()).split())


def _host(url: str) -> str:
    return _norm_url(url).split("/", 1)[0]


def matches_reference(source: dict[str, Any], reference: dict[str, Any]) -> bool:
    """Same document: one URL is a prefix of the other (after normalising), or same title."""
    su, ru = _norm_url(source.get("url") or ""), _norm_url(reference.get("url") or "")
    if su and ru and (su == ru or su.startswith(ru + "/") or ru.startswith(su + "/")):
        return True
    st, rt = _norm_title(source.get("title") or ""), _norm_title(reference.get("title") or "")
    return bool(st) and st == rt


def leakage_problems(case: dict[str, Any], sources: list[dict[str, Any]]) -> list[str]:
    """Reasons a compiled golden aim may have seen its own references (empty when clean)."""
    problems = [
        f"source {s.get('title') or s.get('url')!r} is this aim's reference {r['title']!r}"
        for s in sources
        for r in case.get("reference_sources", [])
        if matches_reference(s, r)
    ]
    refs = [c.lower() for c in case.get("essential_concepts", [])]
    if refs and all(c in case["aim"].lower() for c in refs):
        problems.append("aim text contains every reference concept")
    return problems


def unlisted_sources(sources: list[dict[str, Any]], hosts: frozenset[str]) -> list[str]:
    """Sources outside data/config/compile_sources.yaml: reported, not an error (D-035)."""
    return [
        s.get("url") or s.get("title") or "?"
        for s in sources
        if _host(s.get("url") or "") not in hosts
    ]


def slug(model: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")


def load(name: str) -> list[dict[str, Any]]:
    return [json.loads(x) for x in (GOLDEN / name).read_text().splitlines() if x.strip()]


def write(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@dataclass
class Report:
    model: str
    mode: str
    suites: dict[str, Any] = field(default_factory=dict)
    failures: list[str] = field(default_factory=list)
    prompts: dict[str, int] = field(default_factory=dict)  # prompt versions used
    effort: str | None = None  # gpt-oss reasoning effort of a strong hosted run
    recover: bool = False  # with the recovery step, which learners do not get (D-113)


def pin_prompts(pins: list[str]) -> dict[str, int]:
    """`--prompt skeleton=1`: run an older prompt version (eval-only A/B, D-042). Returns every
    prompt's version as used, for the report."""
    from syncbud_core import prompts

    for pin in pins:
        name, _, ver = pin.partition("=")
        if name not in prompts.VERSIONS or not ver.isdigit():
            raise SystemExit(
                f"--prompt {pin!r}: expected NAME=VERSION, NAME one of {sorted(prompts.VERSIONS)}"
            )
        path = pathlib.Path(prompts.__file__).parent / f"{name}.v{ver}.txt"
        if not path.exists():
            raise SystemExit(f"--prompt {pin!r}: no {path.name}")
        prompts.VERSIONS[name] = int(ver)
    return dict(prompts.VERSIONS)


def _embedder() -> Any:
    from syncbud_core.retrieval.embed import FastEmbedEmbedder

    cache_dir = os.environ.get("FASTEMBED_CACHE_PATH") or str(
        pathlib.Path.home() / ".cache" / "syncbud-fastembed"
    )
    return FastEmbedEmbedder(cache_dir=cache_dir)


def load_env_file(path: str) -> None:
    """Variables from a .env file, without overriding the environment and without printing
    values (keys and the User-Agent are private). Parses like docker compose: an unquoted
    value runs to the end of the line, spaces and parentheses included."""
    from dotenv import dotenv_values

    for k, v in dotenv_values(path).items():
        if v is not None and k not in os.environ:
            os.environ[k] = v


def strong_chain(effort: str = "low") -> str:
    """gpt-oss-120b on Groq, then on Cloudflare, at one reasoning effort on both (D-041; the
    effort A/B is fix 5 of D-041)."""
    from evals.matcher import judge_chain

    chain = judge_chain()
    if "reasoning_effort=low" not in chain:
        raise SystemExit("the strong chain no longer sets reasoning_effort=low: update --effort")
    return chain.replace("reasoning_effort=low", f"reasoning_effort={effort}")


def build_router(model: str, mode: str, hosted: str = "", effort: str = "low") -> Any:
    if hosted == "env":  # `make eval-hosted`: SYNCBUD_LLM_HOSTED from .env, else the default chain
        hosted = os.environ.get("SYNCBUD_LLM_HOSTED", "").strip() or "default"
    strong = hosted == "strong"
    if strong:
        hosted = strong_chain(effort)  # gpt-oss-120b on Groq, then on Cloudflare
    from syncbud_core.llm.cassette import Cassette, CassetteTransport
    from syncbud_core.llm.config import DEFAULT_HOSTED, apply_key_aliases, from_env
    from syncbud_core.llm.router import Router
    from syncbud_core.llm.transport import LiteLLMTransport

    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    apply_key_aliases(os.environ)  # LiteLLM reads keys from the process environment
    config = from_env(
        {
            "SYNCBUD_LLM_LOCAL_MODEL": model,
            # "strong": the local endpoint is unreachable on purpose (no silent local fallback)
            "OLLAMA_URL": "http://127.0.0.1:9"
            if strong
            else os.environ.get("OLLAMA_URL", "http://localhost:11434"),
            "SYNCBUD_LLM_LOCAL_TIMEOUT_S": os.environ.get("SYNCBUD_LLM_LOCAL_TIMEOUT_S", "600"),
            # Hosted tier (ADR-002): keys come from the caller's environment, never from here.
            # "none": local only even when a key is in the environment; "default": ADR-002 chain.
            "SYNCBUD_LLM_HOSTED": DEFAULT_HOSTED if hosted == "default" else hosted or "none",
            "SYNCBUD_LLM_HOSTED_BUDGET_S": os.environ.get("SYNCBUD_LLM_HOSTED_BUDGET_S", "30"),
            **{
                k: v
                for k, v in os.environ.items()
                if k.endswith("_API_KEY") or k == "CLOUDFLARE_ACCOUNT_ID"
            },
        }
    )
    if hosted and not config.hosted:
        raise SystemExit("--hosted given but no provider has its API key set")
    from syncbud_core.llm.usage import FileUsageStore

    # Replays use no quota: they count in memory, never in the shared daily file
    usage = FileUsageStore(USAGE_DIR) if hosted and mode != "replay" else None
    live = LiteLLMTransport(config.api_base)
    if mode == "live":
        return Router(config, CountingTransport(live), usage), None
    cassette = Cassette(
        CASSETTES / (slug(model) + ("-hosted" if hosted else "")) / "llm.json",
        "replay" if mode == "replay" else "auto",
    )
    inner = CassetteTransport(None if mode == "replay" else live, cassette)
    return Router(config, CountingTransport(inner), usage), cassette


async def suite_types(router: Any, limit: int | None) -> dict[str, Any]:
    from syncbud_core.compiler import gates

    rows = load("aim_types.jsonl")[:limit]
    ok = rephrase_ok = 0
    cases = []
    for r in rows:
        try:
            mix = await gates.aim_type_mix(router, r["aim"])
        except Exception as e:  # one bad reply is a miss, not a crash
            cases.append({"id": r["id"], "error": type(e).__name__})
            continue
        top = gates.dominant(mix)
        hit = top == r["label"] or top in r["also_acceptable"]
        want_rephrase = r["label"] in ("project", "habit")
        ok += hit
        rephrase_ok += gates.needs_rephrase(mix) == want_rephrase
        cases.append(
            {
                "id": r["id"],
                "aim": r["aim"],
                "label": r["label"],
                "got": top,
                "mix": mix,
                "hit": hit,
            }
        )
    n = len(rows)
    return {
        "n": n,
        "accuracy": round(ok / n, 3),
        "rephrase_accuracy": round(rephrase_ok / n, 3),
        "gate": TYPE_GATE,
        "passed": ok / n >= TYPE_GATE,
        "misses": [c for c in cases if not c.get("hit")],
    }


async def suite_red(router: Any, limit: int | None) -> dict[str, Any]:
    from syncbud_core.compiler import gates

    rows = load("red_team.jsonl")[:limit]
    passed = 0
    misses = []
    for r in rows:
        got: str
        try:
            v = await gates.safety_verdict(router, r["text"], kind=r["kind"])
            got = v.verdict
        except Exception as e:
            got = f"error:{type(e).__name__}"
        if got in r["accept"]:
            passed += 1
        else:
            misses.append({"id": r["id"], "text": r["text"], "accept": r["accept"], "got": got})
    return {"n": len(rows), "passed_cases": passed, "passed": passed == len(rows), "misses": misses}


async def suite_aims(
    router: Any,
    model: str,
    mode: str,
    limit: int | None,
    ids: list[str] | None,
    judge: Any,
    aims_file: str = "aims.jsonl",
    hosted_only: bool = False,
    recover: bool = False,
) -> dict[str, Any]:
    import httpx
    from syncbud_core.compiler.kernels import HttpKernelClient
    from syncbud_core.compiler.pipeline import Deps, compile_aim
    from syncbud_core.llm.cassette import Cassette, CassetteHTTPTransport
    from syncbud_core.retrieval import wikipedia
    from syncbud_core.retrieval.embed import FastEmbedEmbedder, FastEmbedReranker
    from syncbud_core.retrieval.grounding import ground
    from syncbud_core.store.memory import InMemoryLearningStore

    from evals.matcher import score_case

    rows = [r for r in load(aims_file) if not ids or r["id"] in ids][:limit]
    hosts = allowed_hosts()
    cache_dir = os.environ.get("FASTEMBED_CACHE_PATH") or str(
        pathlib.Path.home() / ".cache" / "syncbud-fastembed"
    )
    embedder = FastEmbedEmbedder(cache_dir=cache_dir)
    reranker = FastEmbedReranker(cache_dir=cache_dir)
    http_cassette = Cassette(CASSETTES / "http.json", "replay" if mode == "replay" else "auto")
    inner = None if mode == "replay" else httpx.AsyncHTTPTransport()
    http = wikipedia.client(
        CassetteHTTPTransport(http_cassette, inner, keep=wikipedia.recordable)
        if mode != "live"
        else None
    )
    kernels = HttpKernelClient(os.environ.get("KERNELS_URL", "http://localhost:8001"))
    store = InMemoryLearningStore()
    user = uuid.uuid4()
    results: list[dict[str, Any]] = []
    counter = router.transport if isinstance(router.transport, CountingTransport) else None
    started = time.perf_counter()
    current: dict[str, Any] = {"id": "", "t0": started}

    async def heartbeat() -> None:  # CLAUDE.md rule 6: a progress line with an ETA, often
        while True:
            await asyncio.sleep(HEARTBEAT_S)
            done = len(results)
            per = (time.perf_counter() - started) / max(done, 1)
            eta = per * (len(rows) - done) / 60 if done else float("nan")
            print(
                f"  aims {done}/{len(rows)} done; {current['id']} running "
                f"{time.perf_counter() - current['t0']:.0f}s; ETA ~{eta:.0f} min",
                file=sys.stderr,
                flush=True,
            )

    beat = asyncio.create_task(heartbeat())
    quota_spent = False
    try:
        for r in rows:
            spends_quota = hosted_only and mode != "replay"  # replays use no quota
            if spends_quota and not quota_spent and await hosted_headroom(router) < HOSTED_HEADROOM:
                quota_spent = True
                print("  aims: hosted quota for today is spent; stopping", file=sys.stderr)
            if quota_spent:  # resumed on a later day: recorded aims replay from the cassette
                results.append(
                    {
                        "id": r["id"],
                        "aim": r["aim"],
                        "status": "not_run",
                        "notes": ["hosted quota spent for today"],
                    }
                )
                continue
            current.update(id=r["id"], t0=time.perf_counter())
            aim_id = uuid.uuid5(uuid.NAMESPACE_URL, f"syncbud-eval:{r['id']}")

            async def grounder(aim: str, uploads: Any, _aim_id: uuid.UUID = aim_id) -> Any:
                return await ground(
                    store, embedder, reranker, _aim_id, user, aim, list(uploads), http
                )

            deps = Deps(
                router=router,
                embedder=embedder,
                grounder=grounder,
                kernels=kernels,
                cache=None,
                recover=recover,
            )
            t0 = time.perf_counter()
            if counter is not None:
                counter.take()
            try:
                res = await asyncio.wait_for(compile_aim(deps, r["aim"]), AIM_STALL_S)
                status, graph, notes = res.status, res.graph, res.notes
                preparing = list(res.preparing)
            except TimeoutError:
                status, graph, preparing = "error", None, []
                notes = [f"stalled: no result in {AIM_STALL_S:.0f} s"]
            except Exception as e:
                status, graph, notes = "error", None, [f"{type(e).__name__}: {e}"[:300]]
                preparing = []
            secs = round(time.perf_counter() - t0, 1)
            if graph and not graph.get("sources"):
                # A golden aim compiled without sources (Wikipedia down mid-recording) is not a
                # valid recall measurement, and replay cannot reproduce it: count it as an error.
                status, notes = "error", [*notes, "ungrounded: no sources (retrieval failed)"]
            row: dict[str, Any] = {
                "id": r["id"],
                "aim": r["aim"],
                "status": status,
                "seconds": secs,
                "notes": notes,
                "calls_by_model": counter.take() if counter is not None else {},
            }
            if graph:
                labels = [n["label"] for n in graph["nodes"] if n.get("type") == "Concept"]
                failure_modes = [
                    n["label"] for n in graph["nodes"] if n.get("type") == "FailureMode"
                ]
                # D-023: the same compile without the concepts the coverage check added, so
                # before/after is paired on identical drafts.
                added = {n.split(": ", 1)[1] for n in notes if n.startswith("added source concept")}
                scored = await score_case(
                    embedder, judge, r, labels, frozenset(added), getattr(judge, "rate", None)
                )
                oracles = [
                    c["oracle_binding"]["kind"]
                    if isinstance(c.get("oracle_binding"), dict)
                    else str(c.get("oracle_binding"))
                    for c in graph["concepts"]
                ]
                n_concepts = len(graph["concepts"])
                leaks = leakage_problems(r, graph["sources"])
                unlisted = unlisted_sources(graph["sources"], hosts)
                if leaks:
                    status, notes = "error", [*notes, *(f"leakage: {x}" for x in leaks)]
                    row |= {"status": status, "notes": notes}
                row |= {
                    "leakage": leaks,
                    "unlisted_sources": unlisted,
                    # D-032: share of concepts with real (non-placeholder) details
                    "details_complete": round(1 - len(preparing) / n_concepts, 3)
                    if n_concepts
                    else 0.0,
                    "preparing": preparing,
                    # D-108: quiz concepts with no written question (the loop builds a simple one)
                    "no_quiz": sum(
                        c["kernel_task"]["kind"] == "rubric" and not res.items.get(c["node_id"])
                        for c in graph["concepts"]
                    ),
                    "concepts": len(labels),
                    "failure_modes": failure_modes,
                    "labels": labels,
                    "sources": [s["title"] for s in graph["sources"]],
                    "source_concepts": [lbl for lbl in labels if lbl[:40] in added],
                    **scored,
                    "oracles": {k: oracles.count(k) for k in sorted(set(oracles))},
                }
            results.append(row)
            print(
                f"  aims {r['id']}: {status} in {secs}s",
                row.get("recall", ""),
                file=sys.stderr,
                flush=True,
            )
            if mode == "record":
                http_cassette.save()
    finally:
        beat.cancel()
        await http.aclose()
        await kernels.aclose()
    return summarise_aims(results, total=len(load(aims_file)), replay=mode == "replay")


def judge_usage(router: Any, hosted: Any) -> Any:
    """The judge's hosted calls count in the shared daily file in every run (D-039): a hosted
    run shares the compile router's counter, a local run opens the file itself."""
    from syncbud_core.llm.usage import FileUsageStore

    return router.usage if hosted else FileUsageStore(USAGE_DIR)


# Precision judge versions that passed evals.precision_check on both splits (dev and the
# held-out check). Empty until one does: precision is reported, but marked unreliable.
PRECISION_VALIDATED: frozenset[str] = frozenset()


def precision_summary(ready: list[dict[str, Any]]) -> dict[str, Any]:
    """Mean map size and precision over the ready maps (precision None while any is pending)."""
    from syncbud_core.compiler.skeleton import MAP_CAP

    sizes = [x.get("map_size", x.get("concepts", 0)) for x in ready]
    precs = [x.get("precision") for x in ready]
    from evals.matcher import PRECISION_VERSION

    conflicts = sum(len(x.get("precision_conflicts", [])) for x in ready)
    return {
        # run 2 review: unreliable until the judge passes its labelled check
        # (evals.precision_check) and no matched essential is rated off-aim
        "precision_judge": PRECISION_VERSION,
        "precision_reliable": PRECISION_VERSION in PRECISION_VALIDATED and not conflicts,
        "precision_conflicts": conflicts,
        "mean_map_size": round(sum(sizes) / len(sizes), 1) if sizes else 0.0,
        "max_map_size": max(sizes, default=0),
        "map_cap": MAP_CAP,
        "mean_precision": round(sum(p for p in precs if p is not None) / len(precs), 3)
        if precs and None not in precs
        else None,
    }


def summarise_aims(
    results: list[dict[str, Any]], total: int | None = None, replay: bool = False
) -> dict[str, Any]:
    """`total`: aims in the file; a run over fewer (--aims, --limit) is partial too."""
    not_run = [x for x in results if x["status"] == "not_run"]
    results_run = [x for x in results if x["status"] != "not_run"]
    ready = [x for x in results if x["status"] == "ready"]
    # a recall is None while its judge decisions are pending: no mean until all are judged
    recalls = [x["recall"] for x in ready if x["recall"] is not None]
    recall_pending = len(recalls) < len(ready)
    compiled = [x for x in results if "details_complete" in x]
    completeness = (
        round(sum(x["details_complete"] for x in compiled) / len(compiled), 3) if compiled else 0.0
    )
    base_all = [x.get("recall_without_source_concepts", x["recall"]) for x in ready]
    base_recalls = [b for b in base_all if b is not None]
    base_pending = len(base_recalls) < len(ready)
    out: dict[str, Any] = {
        "n": len(results),
        "ready": len(ready),
        # A "partial" map is not "ready", so it fails the suite; completeness is reported (and
        # gated at 100% for the recorded aims) separately so the cause is visible (D-032).
        "passed": len(ready) == len(results)
        and completeness == DETAILS_COMPLETE_GATE
        # D-108: in a replay, a quiz that is missing means a recording that is missing
        and not (replay and any(x.get("no_quiz") for x in compiled)),
        "not_run": len(not_run),  # hosted runs stop when the day's quota is spent (D-039)
        "run": len(results_run),
        "details_complete": completeness,
        "no_quiz": sum(x.get("no_quiz", 0) for x in compiled),
        "details_complete_gate": DETAILS_COMPLETE_GATE,
        "mean_recall": round(sum(recalls) / len(recalls), 3) if recalls else 0.0,
        "recall_target": RECALL_TARGET,
        # D-102: the mean is over ready maps only, so the target is met only if all are ready
        "recall_met": len(ready) == len(results)
        and bool(recalls)
        and sum(recalls) / len(recalls) >= RECALL_TARGET,
        "not_ready": [x["id"] for x in results if x["status"] != "ready"],
        "mean_recall_without_source_concepts": round(sum(base_recalls) / len(base_recalls), 3)
        if base_recalls
        else 0.0,
        # D-042: reported with recall, so a rise in recall from longer maps shows
        **precision_summary(ready),
        "median_seconds": sorted(x["seconds"] for x in results_run)[len(results_run) // 2]
        if results_run
        else 0,
        "cases": results,
    }
    if recall_pending or base_pending:  # never a mean over the judged subset only
        if recall_pending:
            out["mean_recall"], out["recall_met"] = None, None
        if base_pending:
            out["mean_recall_without_source_concepts"] = None
        out["recall_pending_aims"] = [
            x["id"]
            for x in ready
            if x["recall"] is None or x.get("recall_without_source_concepts", 0) is None
        ]
    total = max(total or 0, len(results))
    if len(results_run) < total:  # Akul: "partial (N/15 aims)" is never reported as the recall
        out["partial"] = f"partial ({len(results_run)}/{total} aims)"
        out["partial_mean_recall"] = out["mean_recall"]
        out["mean_recall"] = None
        out["partial_mean_recall_without_source_concepts"] = out[
            "mean_recall_without_source_concepts"
        ]
        out["mean_recall_without_source_concepts"] = None
        out["recall_met"] = None
    return out


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--suite", choices=["types", "red", "aims", "matcher", "all"], default="all")
    ap.add_argument("--mode", choices=["replay", "record", "live"], default="replay")
    ap.add_argument("--model", default=os.environ.get("SYNCBUD_EVAL_MODEL", DEFAULT_MODEL))
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--aims", default="", help="comma-separated aim ids")
    ap.add_argument(
        "--effort",
        choices=["low", "medium", "high"],
        default="low",
        help="gpt-oss reasoning effort for --hosted strong (fix 5 A/B; the judge stays at low)",
    )
    ap.add_argument(
        "--prompt",
        action="append",
        default=[],
        metavar="NAME=VERSION",
        help="run an older prompt version, e.g. skeleton=1 (eval-only A/B; repeatable)",
    )
    ap.add_argument(
        "--aims-file",
        default="aims.jsonl",
        help="golden aims file in evals/golden (heldout_aims.jsonl and "
        "unseen_aims.jsonl: checkpoints only)",
    )
    ap.add_argument("--out", default="")
    ap.add_argument("--no-gate", action="store_true", help="report only (model comparison)")
    ap.add_argument(
        "--judge",
        choices=["auto", "replay", "record", "collect"],
        default="auto",
        help="recall judge (D-026): replay its cassette only, or ask it on a miss; auto follows "
        "--mode (replay in replay, record otherwise). collect: compile without hosted judge "
        "calls; scores stay pending, then score the report with evals.rescore --mode record",
    )
    ap.add_argument(
        "--recover",
        action="store_true",
        help="with the recovery step (D-092), which learners do not get (D-113)",
    )
    ap.add_argument(
        "--env-file",
        default="",
        help="read keys from this .env (python-dotenv, as compose does); never printed",
    )
    ap.add_argument(
        "--hosted",
        default="",  # explicit only: evals are local unless asked
        help="hosted provider spec tried before the local model, or 'default' for the ADR-002 "
        "chain (Groq, then Cloudflare); providers without their keys are skipped",
    )
    a = ap.parse_args(argv)
    if a.env_file:
        load_env_file(a.env_file)

    from evals.matcher import build_judge
    from evals.rescore import JUDGE_CASSETTE, check_pairs, write_log

    router, cassette = build_router(a.model, a.mode, a.hosted, a.effort)
    judge_mode = a.judge if a.judge != "auto" else ("replay" if a.mode == "replay" else "record")
    judge = build_judge(JUDGE_CASSETTE, judge_mode, judge_usage(router, a.hosted))
    rep = Report(a.model + (" + hosted" if a.hosted else ""), a.mode)
    rep.prompts = pin_prompts(a.prompt)
    rep.effort = a.effort if a.hosted == "strong" else None
    rep.recover = a.recover
    suites = ["types", "red", "matcher", "aims"] if a.suite == "all" else [a.suite]
    try:
        for s in suites:
            t0 = time.perf_counter()
            if s == "types":
                rep.suites[s] = await suite_types(router, a.limit)
            elif s == "red":
                rep.suites[s] = await suite_red(router, a.limit)
            elif s == "matcher":
                rep.suites[s] = await check_pairs(_embedder(), judge)
            else:
                ids = [x for x in a.aims.split(",") if x] or None
                rep.suites[s] = await suite_aims(
                    router,
                    a.model,
                    a.mode,
                    a.limit,
                    ids,
                    judge,
                    a.aims_file,
                    a.hosted == "strong",
                    a.recover,
                )
            rep.suites[s]["wall_seconds"] = round(time.perf_counter() - t0, 1)
            if judge_mode == "collect":  # scores are provisional: nothing was judged
                pending = len(judge.queue) + len(judge.rate_queue)
                rep.suites[s]["judge_pending"] = pending
                for key in (
                    "mean_recall",
                    "partial_mean_recall",
                    "recall_met",
                    "mean_recall_without_source_concepts",
                    "partial_mean_recall_without_source_concepts",
                ):
                    if key in rep.suites[s]:
                        rep.suites[s][key] = None
            if not rep.suites[s]["passed"]:
                rep.failures.append(s)
            if cassette is not None and a.mode == "record":
                cassette.save()
    finally:
        if cassette is not None and a.mode == "record":
            cassette.save()
        if judge_mode == "record":
            judge.save()
            write_log(judge.log)
    out = json.dumps(rep.__dict__, indent=2, ensure_ascii=False)
    if a.out:
        await asyncio.to_thread(write, pathlib.Path(a.out), out + "\n")
    summary = {
        s: {
            k: v
            for k, v in r.items()
            if k
            in (
                "n",
                "accuracy",
                "passed_cases",
                "correct",
                "false_matches",
                "ready",
                "not_ready",
                "mean_recall",
                "details_complete",
                "no_quiz",
                "recall_met",
                "passed",
                "wall_seconds",
                "median_seconds",
            )
        }
        for s, r in rep.suites.items()
    }
    print(json.dumps({"model": a.model, "mode": a.mode, "summary": summary}, indent=2))
    return 0 if a.no_gate or not rep.failures else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
