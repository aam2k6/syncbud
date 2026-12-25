"""Validate the precision judge (D-042) on labelled (aim, label) pairs, like the matcher pairs
(run 2 review, Akul): every golden essential, and every map label the matcher linked to one,
must be rated relevant and intro; the negatives must not be.

  uv run python -m evals.precision_check --env-file .env --mode record --split dev

`dev` is for prompt work; `check` (the held-out aims) is measured once a prompt is final, never
tuned on. Ratings are cached in the judge cassette, so a replay costs nothing.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import sys
from collections import defaultdict
from typing import Any

from evals.matcher import PRECISION_VERSION, LLMJudge, build_judge

ROOT = pathlib.Path(__file__).resolve().parent
LABELS = ROOT / "golden" / "precision_labels.jsonl"
GATE = 0.95  # accuracy on the approved rows of a split, and separately on its negatives
# Rows that gate: approved ones. DRAFT rows (machine-linked matched labels, and the negatives
# until Akul approves them) are scored and reported, never hidden, but cannot pass the gate.
APPROVED = "approved"


def load(split: str) -> list[dict[str, Any]]:
    rows = [json.loads(x) for x in LABELS.read_text().splitlines() if x.strip()]
    return [r for r in rows if split == "all" or r["split"] == split]


def score(rows: list[dict[str, Any]], ratings: list[dict[str, Any] | None]) -> dict[str, Any]:
    """Accuracy of `good` (relevant and intro) against the labels, by source."""
    by: dict[str, list[bool]] = defaultdict(list)
    wrong = []
    for r, got in zip(rows, ratings, strict=True):
        good = bool(got and got["relevant"] and got["intro"])
        kind = r["source"].split(" (")[0]
        by[kind].append(good == r["good"])
        if good != r["good"]:
            wrong.append(
                {
                    "aim": r["aim_id"],
                    "label": r["label"],
                    "expected_good": r["good"],
                    "relevant": got and got["relevant"],
                    "intro": got and got["intro"],
                    "reason": got and got["reason"],
                }
            )
    n = len(rows)
    correct = n - len(wrong)
    approved = [r for r in rows if r["status"].startswith(APPROVED)]
    bad = {(w["aim"], w["label"]) for w in wrong}
    ok_approved = sum((r["aim_id"], r["label"]) not in bad for r in approved)
    negs = [r for r in rows if not r["good"]]
    ok_negs = sum((r["aim_id"], r["label"]) not in bad for r in negs)
    approved_off = [
        w
        for w in wrong
        if w["expected_good"]
        and any(
            r["aim_id"] == w["aim"]
            and r["label"] == w["label"]
            and r["status"].startswith(APPROVED)
            for r in approved
        )
    ]
    drafts = sum(not r["status"].startswith(APPROVED) for r in rows)
    return {
        "judge": PRECISION_VERSION,
        "n": n,
        "correct": correct,
        "accuracy": round(correct / n, 3) if n else 0.0,
        "by_source": {k: f"{sum(v)}/{len(v)}" for k, v in sorted(by.items())},
        "approved_accuracy": round(ok_approved / len(approved), 3) if approved else None,
        "negative_accuracy": round(ok_negs / len(negs), 3) if negs else None,
        "approved_positives_rated_off_aim": len(approved_off),
        "draft_rows": drafts,
        # a pass needs approved negatives too: while they are DRAFT the gate cannot pass
        "passed": bool(approved)
        and ok_approved / len(approved) >= GATE
        and not approved_off
        and bool(negs)
        and all(r["status"].startswith(APPROVED) for r in negs)
        and ok_negs / len(negs) >= GATE,
        "wrong": wrong,
    }


async def run(judge: LLMJudge, rows: list[dict[str, Any]]) -> list[dict[str, Any] | None]:
    by_aim: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(rows):
        by_aim[r["aim"]].append(i)
    out: list[dict[str, Any] | None] = [None] * len(rows)
    for aim, idx in by_aim.items():
        got = await judge.rate(aim, [rows[i]["label"] for i in idx])
        for i, g in zip(idx, got, strict=True):
            out[i] = g
    return out


async def main(argv: list[str] | None = None) -> int:
    from evals.harness import USAGE_DIR, load_env_file
    from evals.rescore import JUDGE_CASSETTE

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", choices=["dev", "check", "all"], default="dev")
    ap.add_argument("--mode", choices=["replay", "record"], default="replay")
    ap.add_argument("--env-file", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    if a.env_file:
        load_env_file(a.env_file)
    from syncbud_core.llm.usage import FileUsageStore

    judge = build_judge(
        JUDGE_CASSETTE,
        "collect" if a.mode == "record" else "replay",
        FileUsageStore(USAGE_DIR),  # hosted calls count in the shared daily file (D-039)
    )
    rows = load(a.split)
    try:
        if a.mode == "record":
            await run(judge, rows)  # queue every unrated label
            print(f"precision: {len(judge.rate_queue)} labels to rate", file=sys.stderr)
            print(f"precision: {await judge.flush()} requests", file=sys.stderr)
            judge.mode = "replay"
        result = score(rows, await run(judge, rows))
    finally:
        judge.save()
    text = json.dumps({"split": a.split, **result}, indent=1, ensure_ascii=False)
    if a.out:
        await asyncio.to_thread(pathlib.Path(a.out).write_text, text + "\n")
    print(text)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
