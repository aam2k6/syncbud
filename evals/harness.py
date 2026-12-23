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
# D-035 leakage guard: golden references are never compile sources. Eval compiles get no
# uploads, so every source must be a public web page of an allowed kind.
EVAL_SOURCE_KINDS = frozenset({"wikipedia"})


def leakage_problems(case: dict[str, Any], sources: list[dict[str, Any]]) -> list[str]:
    """Reasons a compiled golden aim may have seen its own references (empty when clean)."""
    problems = []
    for s in sources:
        url = s.get("url") or ""
        if s.get("kind") not in EVAL_SOURCE_KINDS:
            problems.append(f"source kind {s.get('kind')!r} not allowed in evals")
        if not url.startswith("https://") or "golden" in url.lower() or "syncbud" in url.lower():
            problems.append(f"source url not a public reference page: {url[:120]!r}")
    refs = [c.lower() for c in case.get("essential_concepts", [])]
    if refs and all(c in case["aim"].lower() for c in refs):
        problems.append("aim text contains every reference concept")
    return problems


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


def build_router(model: str, mode: str, hosted: str = "") -> Any:
    if hosted == "env":  # `make eval-hosted`: SYNCBUD_LLM_HOSTED from .env, else the default chain
        hosted = os.environ.get("SYNCBUD_LLM_HOSTED", "").strip() or "default"
    from syncbud_core.llm.cassette import Cassette, CassetteTransport
    from syncbud_core.llm.config import DEFAULT_HOSTED, from_env
    from syncbud_core.llm.router import Router
    from syncbud_core.llm.transport import LiteLLMTransport

    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    config = from_env(
        {
            "SYNCBUD_LLM_LOCAL_MODEL": model,
            "OLLAMA_URL": os.environ.get("OLLAMA_URL", "http://localhost:11434"),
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
    live = LiteLLMTransport(config.api_base)
    if mode == "live":
        return Router(config, live), None
    cassette = Cassette(
        CASSETTES / (slug(model) + ("-hosted" if hosted else "")) / "llm.json",
        "replay" if mode == "replay" else "auto",
    )
    return Router(config, CassetteTransport(None if mode == "replay" else live, cassette)), cassette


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
    results = []
    try:
        for r in rows:
            aim_id = uuid.uuid5(uuid.NAMESPACE_URL, f"syncbud-eval:{r['id']}")

            async def grounder(aim: str, uploads: Any, _aim_id: uuid.UUID = aim_id) -> Any:
                return await ground(
                    store, embedder, reranker, _aim_id, user, aim, list(uploads), http
                )

            deps = Deps(
                router=router, embedder=embedder, grounder=grounder, kernels=kernels, cache=None
            )
            t0 = time.perf_counter()
            try:
                res = await compile_aim(deps, r["aim"])
                status, graph, notes = res.status, res.graph, res.notes
                preparing = list(res.preparing)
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
            }
            if graph:
                labels = [n["label"] for n in graph["nodes"] if n.get("type") == "Concept"]
                failure_modes = [
                    n["label"] for n in graph["nodes"] if n.get("type") == "FailureMode"
                ]
                # D-023: the same compile without the concepts the coverage check added, so
                # before/after is paired on identical drafts.
                added = {n.split(": ", 1)[1] for n in notes if n.startswith("added source concept")}
                scored = await score_case(embedder, judge, r, labels, frozenset(added))
                oracles = [
                    c["oracle_binding"]["kind"]
                    if isinstance(c.get("oracle_binding"), dict)
                    else str(c.get("oracle_binding"))
                    for c in graph["concepts"]
                ]
                n_concepts = len(graph["concepts"])
                leaks = leakage_problems(r, graph["sources"])
                if leaks:
                    status, notes = "error", [*notes, *(f"leakage: {x}" for x in leaks)]
                    row |= {"status": status, "notes": notes}
                row |= {
                    "leakage": leaks,
                    # D-032: share of concepts with real (non-placeholder) details
                    "details_complete": round(1 - len(preparing) / n_concepts, 3)
                    if n_concepts
                    else 0.0,
                    "preparing": preparing,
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
        await http.aclose()
        await kernels.aclose()
    ready = [x for x in results if x["status"] == "ready"]
    recalls = [x["recall"] for x in ready]
    compiled = [x for x in results if "details_complete" in x]
    completeness = (
        round(sum(x["details_complete"] for x in compiled) / len(compiled), 3) if compiled else 0.0
    )
    base_recalls = [x.get("recall_without_source_concepts", x["recall"]) for x in ready]
    return {
        "n": len(results),
        "ready": len(ready),
        # A "partial" map is not "ready", so it fails the suite; completeness is reported (and
        # gated at 100% for the recorded aims) separately so the cause is visible (D-032).
        "passed": len(ready) == len(results) and completeness == DETAILS_COMPLETE_GATE,
        "details_complete": completeness,
        "details_complete_gate": DETAILS_COMPLETE_GATE,
        "mean_recall": round(sum(recalls) / len(recalls), 3) if recalls else 0.0,
        "recall_target": RECALL_TARGET,
        "recall_met": bool(recalls) and sum(recalls) / len(recalls) >= RECALL_TARGET,
        "mean_recall_without_source_concepts": round(sum(base_recalls) / len(base_recalls), 3)
        if base_recalls
        else 0.0,
        "median_seconds": sorted(x["seconds"] for x in results)[len(results) // 2]
        if results
        else 0,
        "cases": results,
    }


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
        "--aims-file",
        default="aims.jsonl",
        help="golden aims file in evals/golden (heldout_aims.jsonl: M1.5 checkpoints only)",
    )
    ap.add_argument("--out", default="")
    ap.add_argument("--no-gate", action="store_true", help="report only (model comparison)")
    ap.add_argument(
        "--judge",
        choices=["auto", "replay", "record"],
        default="auto",
        help="recall judge (D-026): replay its cassette only, or ask it on a miss; auto follows "
        "--mode (replay in replay, record otherwise)",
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

    router, cassette = build_router(a.model, a.mode, a.hosted)
    judge_mode = a.judge if a.judge != "auto" else ("replay" if a.mode == "replay" else "record")
    judge = build_judge(JUDGE_CASSETTE, judge_mode)
    rep = Report(a.model + (" + hosted" if a.hosted else ""), a.mode)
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
                    router, a.model, a.mode, a.limit, ids, judge, a.aims_file
                )
            rep.suites[s]["wall_seconds"] = round(time.perf_counter() - t0, 1)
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
                "mean_recall",
                "details_complete",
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
