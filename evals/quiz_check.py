"""Validate the blind quiz checker (D-104) on the labelled sample of D-101. Partial runs say so.

    uv run python -m evals.quiz_check --out evals/reports/quiz-check-local.json
    uv run python -m evals.quiz_check --hosted strong --env-file .env --seed 101 --out ...

A question is dropped unless exactly the marked choice is called right. No tuning on this sample.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

from syncbud_core.compiler import quiz_check

SAMPLE = Path("docs/review/quiz-audit-2026-12-28.jsonl")
SECOND = Path("docs/review/quiz-audit-second-reader-2026-12-28.jsonl")
SAMPLE_SIZE, MIN_CAUGHT, MAX_GOOD_DROPPED = 60, 8, 2  # of 11 unfair and 38 good
UNFAIR = ("wrong", "several_right")


def read(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def agreed(rows: list[dict[str, Any]], second: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adds "gate": "unfair" or "good" where both readers agree, else "disputed" (not gated)."""
    right = {r["n"]: r["right"] for r in second}
    out = []
    for q in rows:
        fair = right[q["n"]] == [q["correct"]]
        gate = "good" if q["label"] == "ok" and fair else "disputed"
        if q["label"] in UNFAIR and not fair:
            gate = "unfair"
        out.append({**q, "gate": gate})
    return out


def agreed_run(hosted: str, batch: int, seed: int) -> bool:
    """D-104: the bar counts only for the strong hosted model, 7 a call, seed 100 or 101."""
    return hosted == "strong" and batch == quiz_check.BATCH and seed in (100, 101)


def score(rows: list[dict[str, Any]], got: list[set[int] | None]) -> dict[str, Any]:
    """An unanswered question is dropped in a compile, and listed here."""
    dropped = [q for q, g in zip(rows, got, strict=True) if g != {q["correct"]}]
    n, d = Counter(q["gate"] for q in rows), Counter(q["gate"] for q in dropped)
    unanswered = [q["n"] for q, g in zip(rows, got, strict=True) if g is None]
    return {
        "questions": len(rows),
        "unfair_caught": d["unfair"],
        "unfair": n["unfair"],
        "good_dropped": d["good"],
        "good": n["good"],
        "disputed_dropped": f"{d['disputed']}/{n['disputed']}",
        "kept": len(rows) - len(dropped),
        "unanswered": unanswered,
        # D-104, fixed before the hosted run; both seeds (100 and 101) must meet it
        "meets_bar": len(rows) == SAMPLE_SIZE
        and not unanswered
        and d["unfair"] >= MIN_CAUGHT
        and d["good"] <= MAX_GOOD_DROPPED,
    }


async def run(args: argparse.Namespace, rows: list[dict[str, Any]]) -> dict[str, Any]:
    from syncbud_core.llm import LLMError
    from syncbud_schemas._schema_files import load_schema
    from syncbud_schemas.compiler.QuizReview import QuizReview

    from evals.harness import build_router

    router, _ = build_router(args.model, "live", args.hosted)
    schema, t0 = load_schema("compiler/QuizReview.json"), time.monotonic()
    providers: Counter[str] = Counter()

    async def ask(messages: list[dict[str, str]]) -> Any:
        r = await router.structured(
            QuizReview,
            "QuizReview",
            schema,
            messages,
            allow_hosted=bool(args.hosted),
            allow_local=not args.hosted,  # never a weaker model in a hosted run
            quota_wait_s=90,
            hosted_budget_s=60,
        )
        providers[r.provider] += 1
        return r.value

    got: list[set[int] | None] = []
    error = None
    for at in range(0, len(rows), args.batch):
        try:
            got += await quiz_check.called_right(
                rows[at : at + args.batch], ask, args.batch, args.seed
            )
        except LLMError as exc:
            error = str(exc)[:200]
            break
        print(f"{len(got)}/{len(rows)}  {time.monotonic() - t0:.0f} s", flush=True)
    done = rows[: len(got)]
    return {
        "model": args.hosted or args.model,
        "batch": args.batch,
        "seed": args.seed,
        "partial": len(done) < len(rows),
        "error": error,
        "answered_by": dict(providers),
        "seconds": round(time.monotonic() - t0, 1),
        **score(done, got),
        "meets_bar": agreed_run(args.hosted, args.batch, args.seed)
        and score(done, got)["meets_bar"],
        "answers": [
            {"n": q["n"], "gate": q["gate"], "called_right": sorted(g) if g is not None else None}
            for q, g in zip(done, got, strict=True)
        ],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="ollama_chat/qwen3:4b-instruct-2507-q4_K_M")
    ap.add_argument("--hosted", default="", choices=["", "strong"])
    ap.add_argument("--env-file")
    ap.add_argument("--batch", type=int, default=quiz_check.BATCH)
    ap.add_argument("--seed", type=int, default=100, help="the order the choices are shown in")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.env_file:
        from evals.harness import load_env_file

        load_env_file(args.env_file)
    rows = agreed(read(SAMPLE), read(SECOND))
    report = asyncio.run(run(args, rows))
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "answers"}, indent=2))


if __name__ == "__main__":
    main()
