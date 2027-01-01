"""Re-score recorded aim reports with the current golden set and matcher (D-026), without
re-running any compile: the compiled Concept labels are already in each report.

  uv run python -m evals.rescore --env-file .env --mode record --pairs \
      evals/reports/eval-local.json evals/reports/eval-hosted.json

Writes `<report>.rescored.json` next to each report (before and after, per aim) and every
judge decision used to evals/reports/judge-log.jsonl. Mode `replay` uses only the recorded
decisions (no network). `record` first collects every question the recorded decisions do not
answer and has the judge answer them in batches (a handful of requests: Groq's free tier allows
100 a day). An answer can raise a follow-up question (a rejected link is matched again without
its label), so collecting repeats until nothing is open; then a last pass scores from the
decisions.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import pathlib
import sys
from collections.abc import Awaitable, Callable
from typing import Any

from evals.harness import precision_summary
from evals.matcher import (
    AUTO_MATCH,
    JUDGE_FLOOR,
    PENDING,
    JudgeItem,
    LLMJudge,
    Match,
    build_judge,
    match_concepts,
    score_case,
)

ROOT = pathlib.Path(__file__).resolve().parent
JUDGE_CASSETTE = ROOT / "cassettes" / "judge" / "decisions.json"  # one decision per question
JUDGE_LOG = ROOT / "reports" / "judge-log.jsonl"
PAIR_BATCH = 10
MAX_ROUNDS = 6  # follow-up questions settle in 2-3 rounds; more means a loop, so fail loudly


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
        after = await score_case(embedder, judge, golden[c["id"]], c["labels"], added, judge.rate)
        cases.append(
            {
                "id": c["id"],
                "status": "ready",
                "sources": c.get("sources", []),
                # an older report counted a pending judge decision as a miss: no number
                "before": {"recall": c["recall"], "missing": c["missing"]}
                if not any(
                    (j.get("provider") or "").find("pending") >= 0 for j in c.get("judged", [])
                )
                else {"recall": None, "missing": c["missing"], "note": "had pending decisions"},
                "after": after,
            }
        )
    ready = [x for x in cases if x["status"] == "ready"]

    def mean(key: str) -> float | None:
        got = [x[key]["recall"] for x in ready]  # None: pending, so no mean
        if None in got:  # pending judge decisions: no mean over a subset
            return None
        return round(sum(got) / len(got), 3) if got else 0.0

    aims = rep["suites"]["aims"]
    total = len(golden_aims())
    run = sum(1 for c in aims["cases"] if c.get("status") != "not_run")
    subs = [x["after"].get("recall_without_source_concepts") for x in ready]
    return {
        "report": str(path.relative_to(ROOT.parent)),
        # Akul: a run over fewer than all tuning aims is "partial (N/15 aims)", never the recall
        "partial": f"partial ({run}/{total} aims)" if run < total else None,
        "pending": sum(len(x["after"].get("recall_pending", [])) for x in ready),
        "mean_recall_without_source_concepts_after": None
        if None in subs or not subs
        else round(sum(subs) / len(subs), 3),
        "model": rep.get("model"),
        "matcher": {"auto_match": AUTO_MATCH, "judge_floor": JUDGE_FLOOR},
        "n": len(cases),
        "ready": len(ready),
        "not_ready": [x["id"] for x in cases if x["status"] != "ready"],
        "mean_recall_before": mean("before"),
        "mean_recall_after": mean("after"),
        **precision_summary([x["after"] for x in ready]),
        "cases": cases,
    }


async def _pair_matches(
    embedder: Any, judge: LLMJudge, rows: list[dict[str, Any]], aims: dict[str, Any], aliased: bool
) -> tuple[list[Match], set[int]]:
    """The bare matcher and judge on each pair, before any scoring override, and the pairs whose
    answer is still pending. `aliased`: with the golden aliases, as scoring calls them."""
    got: list[Match] = []
    unknown: set[int] = set()  # a decision still pending is neither a match nor a reject
    ask: dict[str, list[tuple[int, JudgeItem]]] = {}
    for i, r in enumerate(rows):
        aim, c = aims[r["aim"]], r["concept"]
        names = {c: (aim.get("aliases") or {}).get(c, [])} if aliased else {}
        m = (await match_concepts(embedder, aim["aim"], [c], [r["label"]], names))[0]
        got.append(m)
        if not m.found and m.score >= JUDGE_FLOOR:
            item = JudgeItem(c, names.get(c, []), [(r["label"], m.score)])
            ask.setdefault(r["aim"], []).append((i, item))
    for aim_id, items in ask.items():
        for k in range(0, len(items), PAIR_BATCH):
            chunk = items[k : k + PAIR_BATCH]
            decisions, _ = await judge(aims[aim_id]["aim"], [it for _, it in chunk])
            for (i, _), (label, reason) in zip(chunk, decisions, strict=True):
                if label is None and reason == PENDING:
                    unknown.add(i)
                elif label is not None:
                    got[i].found, got[i].how, got[i].label = True, "judge", label
    return got, unknown


def known_failures() -> list[dict[str, str]]:
    """Wrong answers accepted by name for the "part 1" pull request (ADR-012). None may be added."""
    path = ROOT / "golden" / "matcher_known_failures.json"
    return list(json.loads(path.read_text()))


async def check_pairs(
    embedder: Any,
    judge: LLMJudge,
    name: str = "matcher_pairs.jsonl",
    known: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """The labelled pairs, each with its aim and golden aliases, as in scoring. Gate "pairs": the
    matcher must accept every true pair and reject every false one. Gate "judge_only": a pair an
    alias decides no longer tests the judge, so the judge is asked again without aliases. No
    limit above zero: a wrong answer passes only if that very one was accepted (ADR-012), and an
    accepted one that comes right fails until it is taken off the list (D-114). Pairs marked
    `"same": null` are close calls, reported but not gated."""
    rows = [json.loads(x) for x in (ROOT / "golden" / name).read_text().splitlines() if x.strip()]
    aims: dict[str, Any] = dict(golden_aims())
    aims |= {r["aim"]: {"aim": r["aim_text"]} for r in rows if "aim_text" in r}  # D-095
    got, unknown = await _pair_matches(embedder, judge, rows, aims, aliased=True)
    bare, bare_unknown = await _pair_matches(embedder, judge, rows, aims, aliased=False)
    by_rule = {"contains", "embedding"}
    by_alias = {i for i, m in enumerate(got) if m.how in by_rule and bare[i].how not in by_rule}
    cases = [
        {
            "gate": gate,
            "aim": r["aim"],
            "concept": r["concept"],
            "label": r["label"],
            "same": r["same"],
            "found": ms[i].found,
            "how": ms[i].how,
            "pending": i in open_,
        }
        for gate, ms, open_, only in (
            ("pairs", got, unknown, set(range(len(rows)))),
            ("judge_only", bare, bare_unknown, by_alias),
        )
        for i, r in enumerate(rows)
        if i in only
    ]

    def key(x: dict[str, Any]) -> tuple[str, ...]:
        return (x["gate"], x["aim"], x["concept"], x["label"])

    gated = [x for x in cases if x["same"] is not None]
    answered = [x for x in gated if not x["pending"]]
    wrong = [x for x in answered if x["found"] != x["same"]]
    main = [x for x in answered if x["gate"] == "pairs"]
    main_wrong = [x for x in wrong if x["gate"] == "pairs"]
    if known is None:
        known = known_failures() if name == "matcher_pairs.jsonl" else []
    accepted = {key(x) for x in known}
    unexpected = [x for x in wrong if key(x) not in accepted]
    n_pending = len(gated) - len(answered)
    now_right = sorted(accepted - {key(x) for x in wrong}) if not n_pending else []
    return {
        "n": len(main),
        "correct": len(main) - len(main_wrong),
        "false_matches": sum(not x["same"] for x in main_wrong),
        "missed_true": sum(bool(x["same"]) for x in main_wrong),
        "judge_only_n": len(answered) - len(main),
        "judge_only_wrong": len(wrong) - len(main_wrong),
        "pending": n_pending,
        "passed": not unexpected and not now_right and not n_pending,
        "wrong": wrong,
        "known_failures": [x for x in wrong if key(x) in accepted],
        "known_but_right_now": [list(x) for x in now_right],
        "close_calls": [x for x in cases if x["same"] is None and x["gate"] == "pairs"],
    }


async def answer_all(collect: Callable[[], Awaitable[Any]], judge: LLMJudge) -> int:
    """Collect open questions and have the judge answer them until none is left (D-091: one
    round missed the follow-ups raised by its own answers). Returns the number of rounds that
    asked something."""
    for n in range(MAX_ROUNDS + 1):
        await collect()
        if not judge.queue and not judge.rate_queue:
            return n
        if n == MAX_ROUNDS:
            break
        print(
            f"judge: round {n + 1}: {len(judge.queue)} new questions, "
            f"{len(judge.rate_queue)} concepts to rate",
            file=sys.stderr,
        )
        print(f"judge: {await judge.flush()} requests", file=sys.stderr)
    raise RuntimeError(f"the judge still has open questions after {MAX_ROUNDS} rounds")


def write_log(entries: list[dict[str, Any]]) -> None:
    """The judge's decisions of this run (cassette hits included), one JSON line each,
    appended after a line marking the run (review 2: overwriting lost the history)."""
    import datetime

    JUDGE_LOG.parent.mkdir(parents=True, exist_ok=True)
    with JUDGE_LOG.open("a") as f:
        stamp = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
        f.write(json.dumps({"run": stamp, "decisions": len(entries)}) + "\n")
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


async def main(argv: list[str] | None = None) -> int:
    from syncbud_core.retrieval.embed import FastEmbedEmbedder

    from evals.harness import load_env_file

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("reports", nargs="*")
    ap.add_argument("--mode", choices=["replay", "record"], default="replay")
    ap.add_argument("--env-file", default="")
    ap.add_argument(
        "--pairs-file", default="matcher_pairs.jsonl", help="labelled pairs in evals/golden"
    )
    ap.add_argument("--pairs", action="store_true", help="also check the true/false pairs")
    a = ap.parse_args(argv)
    if a.env_file:
        load_env_file(a.env_file)
    cache_dir = os.environ.get("FASTEMBED_CACHE_PATH") or str(
        pathlib.Path.home() / ".cache" / "syncbud-fastembed"
    )
    embedder = FastEmbedEmbedder(cache_dir=cache_dir)
    from syncbud_core.llm.usage import FileUsageStore

    import evals.harness

    # the judge's calls count in the shared daily file, like every hosted call (D-039)
    usage = FileUsageStore(evals.harness.USAGE_DIR)
    judge = build_judge(JUDGE_CASSETTE, "collect" if a.mode == "record" else "replay", usage)

    async def run(final: bool) -> bool:
        ok = True
        if a.pairs:
            pairs = await check_pairs(embedder, judge, a.pairs_file)
            ok &= pairs["passed"]
            if final:
                print(json.dumps({"pairs": pairs}, indent=1))
        for p in a.reports:
            path = await asyncio.to_thread(pathlib.Path(p).resolve)
            out = await rescore_report(embedder, judge, path)
            if final:
                text = json.dumps(out, indent=2, ensure_ascii=False) + "\n"
                await asyncio.to_thread(path.with_suffix(".rescored.json").write_text, text)
                print(
                    f"{out['report']}: before {out['mean_recall_before']} "
                    f"after {out['mean_recall_after']} ({out['ready']}/{out['n']} ready, "
                    f"left out of the mean: {', '.join(out['not_ready']) or 'none'}); "
                    f"precision {out['mean_precision']}, map size {out['mean_map_size']} "
                    f"(max {out['max_map_size']}, cap {out['map_cap']})",
                    file=sys.stderr,
                )
        return ok

    try:
        if a.mode == "record":
            await answer_all(lambda: run(final=False), judge)
            judge.mode = "replay"
        judge.log.clear()
        ok = await run(final=True)
    finally:
        judge.save()
    write_log(judge.log)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
