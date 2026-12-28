"""Validate the blind quiz checker (D-104) on the labelled sample of D-101. Partial runs say so.

    uv run python -m evals.quiz_check --out evals/reports/quiz-check-local.json
    uv run python -m evals.quiz_check --hosted strong --env-file .env --batch 7 --out ...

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

SAMPLE = Path("docs/review/quiz-audit-2026-12-28.jsonl")
UNFAIR = ("wrong", "several_right")


def score(rows: list[dict[str, Any]], got: list[set[int] | None]) -> dict[str, Any]:
    """Counts per label. An unanswered question is dropped in a compile, and listed here."""
    dropped = [q for q, g in zip(rows, got, strict=True) if g != {q["correct"]}]
    n, d = Counter(q["label"] for q in rows), Counter(q["label"] for q in dropped)
    unfair, caught = sum(n[k] for k in UNFAIR), sum(d[k] for k in UNFAIR)
    return {
        "questions": len(rows),
        "dropped": {k: f"{d[k]}/{n[k]}" for k in sorted(n)},
        "unfair_caught": caught,
        "unfair": unfair,
        "good_dropped": d["ok"],
        "good": n["ok"],
        "unfair_left": unfair - caught,
        "kept": len(rows) - len(dropped),
        "unanswered": [q["n"] for q, g in zip(rows, got, strict=True) if g is None],
    }


async def run(args: argparse.Namespace, rows: list[dict[str, Any]]) -> dict[str, Any]:
    from syncbud_core.compiler import quiz_check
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
            got += await quiz_check.called_right(rows[at : at + args.batch], ask, args.batch)
        except LLMError as exc:
            error = str(exc)[:200]
            break
        print(f"{len(got)}/{len(rows)}  {time.monotonic() - t0:.0f} s", flush=True)
    done = rows[: len(got)]
    return {
        "model": args.hosted or args.model,
        "batch": args.batch,
        "partial": len(done) < len(rows),
        "error": error,
        "answered_by": dict(providers),
        "seconds": round(time.monotonic() - t0, 1),
        **score(done, got),
        "answers": [
            {"n": q["n"], "label": q["label"], "called_right": sorted(g) if g is not None else None}
            for q, g in zip(done, got, strict=True)
        ],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="ollama_chat/qwen3:4b-instruct-2507-q4_K_M")
    ap.add_argument("--hosted", default="", choices=["", "strong"])
    ap.add_argument("--env-file")
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.env_file:
        from evals.harness import load_env_file

        load_env_file(args.env_file)
    rows = [json.loads(line) for line in SAMPLE.read_text().splitlines()]
    report = asyncio.run(run(args, rows))
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "answers"}, indent=2))


if __name__ == "__main__":
    main()
