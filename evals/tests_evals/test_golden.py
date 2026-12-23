"""Shape checks for the golden aim sets; the held-out set never overlaps the tuning set."""

from __future__ import annotations

import json
import pathlib
from typing import Any

from evals.harness import leakage_problems

GOLDEN = pathlib.Path(__file__).resolve().parents[1] / "golden"


def _load(name: str) -> list[dict[str, Any]]:
    return [json.loads(x) for x in (GOLDEN / name).read_text().splitlines() if x.strip()]


def _check(rows: list[dict[str, Any]]) -> None:
    for r in rows:
        assert r["aim"].strip() and len(r["essential_concepts"]) >= 4, r["id"]
        assert set(r.get("aliases", {})) <= set(r["essential_concepts"]), r["id"]
        assert not set(r.get("optional_concepts", [])) & set(r["essential_concepts"]), r["id"]
        assert r["failure_modes"], r["id"]


def test_golden_aims_are_well_formed() -> None:
    _check(_load("aims.jsonl"))


def test_M1_5_heldout_aims_are_separate_and_draft() -> None:
    tuning, heldout = _load("aims.jsonl"), _load("heldout_aims.jsonl")
    _check(heldout)
    assert len(heldout) == 10 and len({r["id"] for r in heldout}) == 10
    assert not {r["id"] for r in heldout} & {r["id"] for r in tuning}
    assert not {r["aim"].lower() for r in heldout} & {r["aim"].lower() for r in tuning}
    assert all(r.get("review", "").startswith("DRAFT") for r in heldout)  # until Akul reviews


# D-035 leakage guard: golden references are never compile sources.
RUNTIME_DIRS = ("services", "packages", "apps/web/src", "data")
GOLDEN_MARKERS = ("evals/golden", "essential_concepts", "heldout_aims", "aims.jsonl")


def test_D_035_runtime_code_never_reads_golden_references() -> None:
    root = pathlib.Path(__file__).resolve().parents[2]
    hits = []
    for d in RUNTIME_DIRS:
        for f in (root / d).rglob("*"):
            if (
                not f.is_file()
                or "node_modules" in f.parts
                or "__pycache__" in f.parts
                or f.suffix not in {".py", ".ts", ".tsx", ".json", ".yaml", ".yml", ".txt"}
            ):
                continue
            text = f.read_text(errors="ignore")
            hits += [f"{f.relative_to(root)}: {m}" for m in GOLDEN_MARKERS if m in text]
    assert hits == []


def test_D_035_eval_sources_must_be_public_wikipedia_pages() -> None:
    case = {"aim": "Understand Bayes' theorem", "essential_concepts": ["prior", "likelihood"]}
    ok = [{"kind": "wikipedia", "url": "https://en.wikipedia.org/wiki/Bayes%27_theorem"}]
    assert leakage_problems(case, ok) == []
    bad: list[dict[str, Any]] = [
        {"kind": "upload", "url": None},
        {"kind": "wikipedia", "url": "https://github.com/x/syncbud/evals/golden/aims.jsonl"},
    ]
    assert len(leakage_problems(case, bad)) == 3
    leaky = {"aim": "Learn prior and likelihood", "essential_concepts": ["prior", "likelihood"]}
    assert leakage_problems(leaky, ok) == ["aim text contains every reference concept"]


def test_D_035_no_golden_aim_names_all_its_references() -> None:
    for name in ("aims.jsonl", "heldout_aims.jsonl"):
        for case in _load(name):
            assert leakage_problems(case, []) == [], case["id"]
