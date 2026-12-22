"""Shape checks for the golden aim sets; the held-out set never overlaps the tuning set."""

from __future__ import annotations

import json
import pathlib
from typing import Any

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
