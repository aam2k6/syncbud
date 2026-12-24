"""M2 linking eval (FR-INT-1; target top-1 >= 0.85 on evals/golden/hobby_linking.jsonl).

  uv run python -m evals.linking --freeze      # resolve each case's title to its Wikidata
                                               # item once and pin it in the golden file
  uv run python -m evals.linking --out r.json  # link every case with the local model

Local model only (no hosted quota). Prints a progress line every 10 cases with an ETA and
stops with an error after 3 failed cases in a row (CLAUDE.md rule 6).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

GOLDEN = Path(__file__).parent / "golden" / "hobby_linking.jsonl"
HELDOUT = Path(__file__).parent / "golden" / "hobby_linking_heldout.jsonl"  # spent on D-054
HELDOUT2 = Path(__file__).parent / "golden" / "hobby_linking_heldout2.jsonl"  # spent on D-055
HELDOUT3 = Path(__file__).parent / "golden" / "hobby_linking_heldout3.jsonl"  # spent on D-056
HELDOUT4 = Path(__file__).parent / "golden" / "hobby_linking_heldout4.jsonl"  # spent on D-057
# Written after Akul's answer-key decision (D-069), frozen and committed before it is run.
HELDOUT5 = Path(__file__).parent / "golden" / "hobby_linking_heldout5.jsonl"
HELDOUT6 = Path(__file__).parent / "golden" / "hobby_linking_heldout6.jsonl"
HELDOUT7 = Path(__file__).parent / "golden" / "hobby_linking_heldout7.jsonl"
TARGET = 0.85
MAX_FAILS_IN_A_ROW = 3


def _name(s: str) -> str:
    """Casefold, no accents, no "(qualifier)", "&" as "and", words singular."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"\([^)]*\)", " ", s.casefold()).replace("&", " and ")
    words = re.sub(r"[^a-z0-9]+", " ", s).split()
    return " ".join(
        w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words
    )


def exact_name(text: str, names: list[str]) -> bool:
    """Akul's answer key (D-069): the item with exactly the learner's name counts as correct
    when it has an English Wikipedia article (`names`: its article title and English label;
    empty when it has no article)."""
    return bool(names) and _name(text) in {_name(n) for n in names if n}


def load(path: Path = GOLDEN) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


async def freeze(path: Path = GOLDEN) -> int:
    from syncbud_core.profiler.linking import describe
    from syncbud_core.profiler.seeds import page_items
    from syncbud_core.retrieval.wikipedia import client

    cases = load(path)
    async with client() as http:
        items = await page_items(http, [c["title"] for c in cases if c["title"]])
        qids = sorted({q for q in items.values() if q})
        info: dict[str, tuple[str, str]] = {}
        for i in range(0, len(qids), 50):  # wbgetentities takes at most 50 ids
            info.update(await describe(http, qids[i : i + 50]))
    bad = 0
    for c in cases:
        if c["title"] is None:
            continue
        q = items.get(c["title"])
        if not q or q not in info:
            print(f"freeze: {c['id']} {c['title']!r} has no item", file=sys.stderr)
            bad += 1
            continue
        c["qid"] = q
    text = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases)
    await asyncio.to_thread(path.write_text, text, "utf-8")
    print(f"freeze: {len(cases) - bad} pinned, {bad} unresolved")
    return 1 if bad else 0


ADJUDICATIONS = Path(__file__).parent / "golden" / "linking_adjudications.json"


def verdicts() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = json.loads(ADJUDICATIONS.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


def judge(
    case_id: str, want: str | None, got: str | None, exact: bool, adj: dict[str, Any]
) -> tuple[bool, bool]:
    """(correct, strict) for one case under the frozen key plus Akul's verdicts (D-082):
    strict = the answer key (frozen key or an accepted item, minus rejected ones);
    correct = strict, or the exact-name rule (D-069) unless the item is rejected."""
    v = adj.get(case_id, {})
    reject = set(v.get("reject", []))
    keys = ({want} | set(v.get("accept", []))) - reject
    strict = got in keys if got is not None else want is None
    return (strict or (exact and got not in reject)), strict


def rejudge(rows: list[dict[str, Any]], adj: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        ok, strict = judge(r["id"], r["want"], r["got"], bool(r.get("exact_name")), adj)
        out.append({**r, "correct": ok, "strict": strict, "adjudicated": r["id"] in adj})
    return out


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [r for r in rows if r["correct"]]
    strict = [r for r in rows if r.get("strict", r["got"] == r["want"])]
    secs = sorted(r["seconds"] for r in rows)
    by_cat: dict[str, list[bool]] = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r["correct"])
    return {
        "cases": len(rows),
        "top1": round(len(ok) / len(rows), 3) if rows else None,
        "top1_strict": round(len(strict) / len(rows), 3) if rows else None,  # answer key only
        "exact_name_accepted": [r["id"] for r in rows if r.get("exact_name")],
        "target": TARGET,
        "median_s": round(statistics.median(secs), 1) if secs else None,
        "p95_s": round(secs[max(0, int(0.95 * len(secs)) - 1)], 1) if secs else None,
        "by_category": {k: f"{sum(v)}/{len(v)}" for k, v in sorted(by_cat.items())},
        # a miss with the answer among the candidates is the pick's fault; without, retrieval's
        "misses_retrieval": sum(
            1 for r in rows if not r["correct"] and r["want"] and not r.get("want_in_candidates")
        ),
        "misses": [
            {k: r[k] for k in ("id", "text", "want", "got", "got_label")}
            for r in rows
            if not r["correct"]
        ],
    }


# The official linking measure (D-075): every held-out set, pooled; frozen by hash. A new set
# is added here and to MANIFEST, never swapped for another.
POOL = (HELDOUT, HELDOUT2, HELDOUT3, HELDOUT4, HELDOUT5, HELDOUT6, HELDOUT7)
MANIFEST = Path(__file__).parent / "golden" / "linking_pool.sha256"


def file_hash(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes in n."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (round(max(0.0, c - h), 3), round(min(1.0, c + h), 3))


def pooled_summary(by_set: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    def part(rows: list[dict[str, Any]]) -> dict[str, Any]:
        k, n = sum(r["correct"] for r in rows), len(rows)
        strict = sum(r.get("strict", r["got"] == r["want"]) for r in rows)
        return {
            "right": k,
            "cases": n,
            "top1": round(k / n, 3) if n else None,
            "ci95": wilson(k, n),
            "top1_strict": round(strict / n, 3) if n else None,
        }

    every = [r for rows in by_set.values() for r in rows]
    s = part(every)
    return {
        "pooled": {**s, "target": TARGET, "met": s["top1"] is not None and s["top1"] >= TARGET},
        "per_set": {k: part(v) for k, v in by_set.items()},
    }


async def run_pooled(out: Path | None) -> int:
    want = MANIFEST.read_text(encoding="utf-8").split()
    got = [x for p in POOL for x in (p.name, file_hash(p))]
    if want != got:
        print("linking: the pooled sets differ from their frozen manifest", file=sys.stderr)
        return 2
    by_set: dict[str, list[dict[str, Any]]] = {}
    for path in POOL:
        rows: list[dict[str, Any]] = []
        code = await run(None, path, collect=rows)
        if code:
            return code
        by_set[path.stem] = rows
    report = pooled_summary(by_set)
    report["rows"] = by_set
    if out:
        await asyncio.to_thread(
            out.write_text, json.dumps(report, indent=1, ensure_ascii=False) + "\n", "utf-8"
        )
    pool = report["pooled"]
    print(
        f"linking pooled: top-1 {pool['top1']} ({pool['right']}/{pool['cases']}), 95% CI "
        f"{pool['ci95']}, target {TARGET}: {'met' if pool['met'] else 'NOT met'}"
    )
    for k, v in report["per_set"].items():
        print(f"  {k}: {v['top1']} ({v['right']}/{v['cases']}), CI {v['ci95']}")
    return 0


async def run(
    out: Path | None, path: Path = GOLDEN, collect: list[dict[str, Any]] | None = None
) -> int:
    from syncbud_core.llm import Router
    from syncbud_core.llm.config import from_env
    from syncbud_core.llm.transport import LiteLLMTransport
    from syncbud_core.profiler.linking import link
    from syncbud_core.profiler.tree import enwiki_title
    from syncbud_core.retrieval.wikipedia import client

    cases = load(path)
    if any(c["title"] and not c["qid"] for c in cases):
        print("linking: run --freeze first", file=sys.stderr)
        return 2
    cfg = from_env(
        {
            "SYNCBUD_LLM_HOSTED": "none",
            "OLLAMA_URL": os.environ.get("OLLAMA_URL", "http://localhost:11434"),
            "SYNCBUD_LLM_LOCAL_TIMEOUT_S": "180",
        }
    )
    router = Router(cfg, LiteLLMTransport(cfg.api_base))
    rows: list[dict[str, Any]] = []
    fails = 0
    start = time.monotonic()
    async with client() as http:
        for i, c in enumerate(cases, 1):
            t = time.monotonic()
            try:
                got = await link(http, router, c["text"], c["category"])
            except Exception as exc:  # counted; a streak of failures stops the run loudly
                fails += 1
                print(f"linking: {c['id']} failed: {type(exc).__name__}: {exc}", file=sys.stderr)
                rows.append(  # a case that fails is a miss, never left out of the score
                    {
                        "id": c["id"],
                        "text": c["text"],
                        "category": c["category"],
                        "want": c["qid"],
                        "got": None,
                        "got_label": f"error: {type(exc).__name__}",
                        "confidence": "error",
                        "correct": False,
                        "candidates": [],
                        "want_in_candidates": False,
                        "seconds": round(time.monotonic() - t, 2),
                    }
                )
                if fails >= MAX_FAILS_IN_A_ROW:
                    print("linking: 3 failures in a row; stopping", file=sys.stderr)
                    return 3
                continue
            fails = 0
            exact = False
            if got.qid and got.qid != c["qid"] and c["qid"] is not None:
                title = await enwiki_title(http, got.qid)
                exact = exact_name(c["text"], [title, got.label] if title else [])
            rows.append(
                {
                    "id": c["id"],
                    "text": c["text"],
                    "category": c["category"],
                    "want": c["qid"],
                    "got": got.qid,
                    "got_label": got.label,
                    "confidence": got.confidence,
                    "correct": judge(c["id"], c["qid"], got.qid, exact, verdicts())[0],
                    "strict": judge(c["id"], c["qid"], got.qid, exact, verdicts())[1],
                    "exact_name": exact,
                    "candidates": [x.qid for x in got.candidates],
                    "want_in_candidates": c["qid"] in {x.qid for x in got.candidates},
                    "seconds": round(time.monotonic() - t, 2),
                }
            )
            if i % 10 == 0 or i == len(cases):
                done = time.monotonic() - start
                eta = done / i * (len(cases) - i)
                right = sum(r["correct"] for r in rows)
                print(
                    f"linking: {i}/{len(cases)}, {right} right; {done:.0f}s, ETA {eta:.0f}s",
                    flush=True,
                )
            await asyncio.sleep(0.2)  # Wikimedia etiquette
    if collect is not None:
        collect.extend(rows)
    s = summary(rows)
    report = {"model": cfg.local.model, "summary": s, "rows": rows}
    if out:
        await asyncio.to_thread(
            out.write_text, json.dumps(report, indent=1, ensure_ascii=False) + "\n", "utf-8"
        )
    print(
        f"linking: top-1 {s['top1']} (target {TARGET}); median {s['median_s']} s; "
        f"misses {[m['text'] for m in s['misses']]}"
    )
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--freeze", action="store_true")
    p.add_argument("--out", type=Path)
    p.add_argument("--pooled", action="store_true", help="the official measure (D-075)")
    p.add_argument(
        "--rejudge", type=Path, help="score a pooled report again under the verdicts (D-082)"
    )
    p.add_argument(
        "--heldout", type=int, choices=(1, 2, 3, 4, 5, 6, 7), help="a frozen held-out set instead"
    )
    a = p.parse_args()
    path = {
        None: GOLDEN,
        1: HELDOUT,
        2: HELDOUT2,
        3: HELDOUT3,
        4: HELDOUT4,
        5: HELDOUT5,
        6: HELDOUT6,
        7: HELDOUT7,
    }[a.heldout]
    if a.rejudge:
        old = json.loads(a.rejudge.read_text(encoding="utf-8"))
        by_set = {k: rejudge(v, verdicts()) for k, v in old["rows"].items()}
        report = {**pooled_summary(by_set), "rows": by_set, "rejudged_from": a.rejudge.name}
        if a.out:
            a.out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", "utf-8")
        pool = report["pooled"]
        print(
            f"rejudged: top-1 {pool['top1']} ({pool['right']}/{pool['cases']}), CI {pool['ci95']}, strict {pool['top1_strict']}"
        )
        for k, v in report["per_set"].items():
            print(f"  {k}: {v['top1']} ({v['right']}/{v['cases']}), strict {v['top1_strict']}")
        return 0
    if a.pooled:
        return asyncio.run(run_pooled(a.out))
    return asyncio.run(freeze(path) if a.freeze else run(a.out, path))


if __name__ == "__main__":
    raise SystemExit(main())
