"""Re-score recorded aim reports with the current golden set and matcher (D-026), without
re-running any compile: the compiled Concept labels are already in each report.

  uv run python -m evals.rescore --env-file .env --mode record --pairs \
      evals/reports/eval-local.json evals/reports/eval-hosted.json

Writes `<report>.rescored.json` next to each report (before and after, per aim). In record
mode it also writes every judge decision of the run to evals/reports/judge-log.jsonl. Mode
`replay` uses only the recorded judge cassette (no network); `record` asks the judge on a
cassette miss.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import pathlib
import sys
from typing import Any

from evals.matcher import (
    AUTO_MATCH,
    JUDGE_FLOOR,
    JudgeItem,
    LLMJudge,
    Match,
    build_judge,
    match_concepts,
    score_case,
)

ROOT = pathlib.Path(__file__).resolve().parent
JUDGE_CASSETTE = ROOT / "cassettes" / "judge" / "llm.json"
JUDGE_LOG = ROOT / "reports" / "judge-log.jsonl"
PAIR_BATCH = 10


def golden_aims() -> dict[str, dict[str, Any]]:
    rows = [json.loads(x) for x in (ROOT / "golden" / "aims.jsonl").read_text().splitlines() if x]
    return {r["id"]: r for r in rows}


async def rescore_report(embedder: Any, judge: LLMJudge, path: pathlib.Path) -> dict[str, Any]:
    rep = json.loads(await asyncio.to_thread(path.read_text))
    golden = golden_aims()
    cases = []
    for c in rep["suites"]["aims"]["cases"]:
        if c.get("status") != "ready" or "labels" not in c:
            cases.append({"id": c["id"], "status": c.get("status")})
            continue
        added = frozenset(lbl[:40] for lbl in c.get("source_concepts", []))
        after = await score_case(embedder, judge, golden[c["id"]], c["labels"], added)
        cases.append(
            {
                "id": c["id"],
                "status": "ready",
                "sources": c.get("sources", []),
                "before": {"recall": c["recall"], "missing": c["missing"]},
                "after": after,
            }
        )
    ready = [x for x in cases if x["status"] == "ready"]

    def mean(key: str) -> float:
        return round(sum(x[key]["recall"] for x in ready) / len(ready), 3) if ready else 0.0

    return {
        "report": str(path.relative_to(ROOT.parent)),
        "model": rep.get("model"),
        "matcher": {"auto_match": AUTO_MATCH, "judge_floor": JUDGE_FLOOR},
        "n": len(cases),
        "ready": len(ready),
        "mean_recall_before": mean("before"),
        "mean_recall_after": mean("after"),
        "cases": cases,
    }


async def check_pairs(embedder: Any, judge: LLMJudge) -> dict[str, Any]:
    """The labelled pairs, each with its aim (the judge always sees the aim, as in scoring).
    The matcher must accept every true pair and reject every false one; pairs marked
    `"same": null` are close calls, reported but not gated."""
    rows = [
        json.loads(x)
        for x in (ROOT / "golden" / "matcher_pairs.jsonl").read_text().splitlines()
        if x.strip()
    ]
    aims = {k: v["aim"] for k, v in golden_aims().items()}
    got: dict[int, Match] = {}
    pending: dict[str, list[tuple[int, JudgeItem]]] = {}
    for i, r in enumerate(rows):
        m = (await match_concepts(embedder, aims[r["aim"]], [r["concept"]], [r["label"]]))[0]
        got[i] = m
        if not m.found and m.score >= JUDGE_FLOOR:
            item = JudgeItem(r["concept"], [], [(r["label"], m.score)])
            pending.setdefault(r["aim"], []).append((i, item))
    for aim_id, items in pending.items():
        for k in range(0, len(items), PAIR_BATCH):
            chunk = items[k : k + PAIR_BATCH]
            decisions, _ = await judge(aims[aim_id], [it for _, it in chunk])
            for (i, _), (label, _reason) in zip(chunk, decisions, strict=True):
                if label is not None:
                    got[i].found, got[i].how, got[i].label = True, "judge", label
    rows_out = [
        {
            "concept": r["concept"],
            "label": r["label"],
            "same": r["same"],
            "found": got[i].found,
            "how": got[i].how,
        }
        for i, r in enumerate(rows)
    ]
    gated = [x for x in rows_out if x["same"] is not None]
    wrong = [x for x in gated if x["found"] != x["same"]]
    false_pos = [w for w in wrong if not w["same"]]
    return {
        "n": len(gated),
        "correct": len(gated) - len(wrong),
        "false_matches": len(false_pos),
        "missed_true": len(wrong) - len(false_pos),
        "passed": not wrong,
        "wrong": wrong,
        "close_calls": [x for x in rows_out if x["same"] is None],
    }


def write_log(entries: list[dict[str, Any]]) -> None:
    """The judge's decisions of this run (cassette hits included), one JSON line each."""
    JUDGE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with JUDGE_LOG.open("w") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


async def main(argv: list[str] | None = None) -> int:
    from syncbud_core.retrieval.embed import FastEmbedEmbedder

    from evals.harness import load_env_file

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("reports", nargs="*")
    ap.add_argument("--mode", choices=["replay", "record"], default="replay")
    ap.add_argument("--env-file", default="")
    ap.add_argument("--pairs", action="store_true", help="also check the true/false pairs")
    a = ap.parse_args(argv)
    if a.env_file:
        load_env_file(a.env_file)
    cache_dir = os.environ.get("FASTEMBED_CACHE_PATH") or str(
        pathlib.Path.home() / ".cache" / "syncbud-fastembed"
    )
    embedder = FastEmbedEmbedder(cache_dir=cache_dir)
    judge, cassette = build_judge(JUDGE_CASSETTE, a.mode)
    ok = True
    try:
        if a.pairs:
            pairs = await check_pairs(embedder, judge)
            ok &= pairs["passed"]
            print(json.dumps({"pairs": pairs}, indent=1))
        for p in a.reports:
            path = await asyncio.to_thread(pathlib.Path(p).resolve)
            out = await rescore_report(embedder, judge, path)
            text = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
            await asyncio.to_thread(path.with_suffix(".rescored.json").write_text, text)
            print(
                f"{out['report']}: before {out['mean_recall_before']} "
                f"after {out['mean_recall_after']} ({out['ready']}/{out['n']} ready)",
                file=sys.stderr,
            )
    finally:
        if a.mode == "record":
            cassette.save()
            write_log(judge.log)
    print(f"judge calls: {judge.calls}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
