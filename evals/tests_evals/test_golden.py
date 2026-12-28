"""Shape checks for the golden aim sets; the held-out set never overlaps the tuning set."""

from __future__ import annotations

import json
import pathlib
from typing import Any

from evals.harness import allowed_hosts, leakage_problems, unlisted_sources

GOLDEN = pathlib.Path(__file__).resolve().parents[1] / "golden"


def _load(name: str) -> list[dict[str, Any]]:
    return [json.loads(x) for x in (GOLDEN / name).read_text().splitlines() if x.strip()]


def _check(rows: list[dict[str, Any]]) -> None:
    for r in rows:
        assert r["aim"].strip() and len(r["essential_concepts"]) >= 4, r["id"]
        concepts = set(r["essential_concepts"]) | set(r.get("optional_concepts", []))
        assert set(r.get("aliases", {})) <= concepts, r["id"]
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
    assert not any("review" in r for r in heldout)  # approved by Akul, 2026-12-23


# Akul approved the held-out set on 2026-12-23: it is frozen. Changing it needs his approval
# and a new hash here (D-034).
HELDOUT_SHA256 = "7adf10510b50644ea07593e4cac035ffc3cdd7d841200e61151a8b65b9d05145"


def test_D_034_heldout_set_is_frozen() -> None:
    import hashlib

    digest = hashlib.sha256((GOLDEN / "heldout_aims.jsonl").read_bytes()).hexdigest()
    assert digest == HELDOUT_SHA256, "heldout_aims.jsonl is frozen (D-034): ask Akul first"


# Frozen after its independent review (D-095): a checkpoint set, never used for tuning.
UNSEEN_SHA256 = "971ae40ae355c540574928fcac016d5802bb6fa1d7c7151e8bbdb1c4975de5c5"


def test_D_095_unseen_aims_are_frozen_and_separate_from_the_other_sets() -> None:
    import hashlib

    from evals.matcher import content_words

    assert hashlib.sha256((GOLDEN / "unseen_aims.jsonl").read_bytes()).hexdigest() == UNSEEN_SHA256
    unseen = _load("unseen_aims.jsonl")
    _check(unseen)
    others = [*_load("aims.jsonl"), *_load("heldout_aims.jsonl")]
    assert len({r["id"] for r in unseen}) == len(unseen) == 10
    assert not {r["id"] for r in unseen} & {r["id"] for r in others}
    assert not {r["aim"].lower() for r in unseen} & {r["aim"].lower() for r in others}
    for r in unseen:  # one name never credits two concepts of the same aim
        owner: dict[tuple[str, ...], str] = {}
        for c in [*r["essential_concepts"], *r.get("optional_concepts", [])]:
            for name in [c, *r["aliases"].get(c, [])]:
                key = tuple(content_words(name))
                assert owner.setdefault(key, c) == c, (r["id"], name)


# Fixed after its independent review (D-097): the lists were corrected before any map was read.
DEV_SHA256 = "9bc177909e8604f14c903250a80d5582c8b7912a325eb18fe218eecd51ac5ca2"


def test_D_097_development_aims_copy_no_names_from_the_other_sets() -> None:
    """No copied aim text; no name or alias of a checkpoint essential (the tuning aims may share a
    term: both sets are for tuning). A reworded subject is not caught here: that needs a
    person (reviewed 2026-12-28, none found)."""
    import hashlib

    from evals.matcher import GENERIC, content_words

    assert hashlib.sha256((GOLDEN / "dev_aims.jsonl").read_bytes()).hexdigest() == DEV_SHA256
    dev = _load("dev_aims.jsonl")
    _check(dev)
    assert len({r["id"] for r in dev}) == len(dev) == 10
    others = [r for n in ("aims", "heldout_aims", "unseen_aims") for r in _load(f"{n}.jsonl")]
    pairs = _load("matcher_pairs_stories.jsonl")
    assert not {r["id"] for r in dev} & ({r["id"] for r in others} | {p["aim"] for p in pairs})
    texts = [*(o["aim"] for o in others), *(p["aim_text"] for p in pairs)]
    taken = {frozenset(content_words(t)) for t in texts}

    def names(r: dict[str, Any], c: str) -> list[str]:
        return [c, *r.get("aliases", {}).get(c, [])]

    for r in dev:
        assert frozenset(content_words(r["aim"])) not in taken, r["id"]
        mine = {frozenset(content_words(n)) for c in r["essential_concepts"] for n in names(r, c)}
        for o in [r2 for n in ("heldout_aims", "unseen_aims") for r2 in _load(f"{n}.jsonl")]:
            theirs = {
                frozenset(content_words(n)) for c in o["essential_concepts"] for n in names(o, c)
            }
            assert not mine & theirs, (r["id"], o["id"], mine & theirs)
        # one name never credits two concepts of the same aim, also with a generic word added
        owner: dict[frozenset[str], str] = {}
        for c in [*r["essential_concepts"], *r["optional_concepts"]]:
            for name in names(r, c):
                words = content_words(name)
                key = frozenset(words - GENERIC or words)
                assert owner.setdefault(key, c) == c, (r["id"], name)


def test_D_095_story_pairs_never_use_the_unseen_aims() -> None:
    unseen, pairs = _load("unseen_aims.jsonl"), _load("matcher_pairs_stories.jsonl")
    assert not {p["aim"] for p in pairs} & {r["id"] for r in unseen}
    names = {c.lower() for r in unseen for c in r["essential_concepts"]}
    assert not {p["concept"].lower() for p in pairs} & names
    assert {p["same"] for p in pairs} == {True, False, None} and all(p["aim_text"] for p in pairs)


# D-035 leakage guard: golden references are never compile sources.
RUNTIME_DIRS = ("services", "packages", "apps/web/src", "data")
GOLDEN_MARKERS = (
    "evals/golden",
    "essential_concepts",
    "heldout_aims",
    "unseen_aims",
    "dev_aims",
    "aims.jsonl",
)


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


def test_D_035_a_compile_source_that_is_the_aims_reference_is_an_error() -> None:
    case = {
        "aim": "Understand Bayes' theorem",
        "essential_concepts": ["prior", "likelihood"],
        "reference_sources": [
            {"title": "MIT OCW 18.05", "url": "https://ocw.mit.edu/courses/18-05-x/"}
        ],
    }
    wiki = {
        "kind": "wikipedia",
        "title": "Bayes' theorem",
        "url": "https://en.wikipedia.org/wiki/B",
    }
    openstax = {"kind": "openstax", "title": "Statistics", "url": "https://openstax.org/books/s"}
    new_kind = {"kind": "other", "title": "Some course notes", "url": "https://example.edu/notes"}
    assert leakage_problems(case, [wiki, openstax, new_kind]) == []  # new sources not blocked
    same_doc = {"kind": "other", "title": "x", "url": "http://www.ocw.mit.edu/courses/18-05-x/p1"}
    same_title = {"kind": "upload", "title": "mit ocw 18.05", "url": None}
    assert len(leakage_problems(case, [same_doc, same_title])) == 2
    leaky = {"aim": "Learn prior and likelihood", "essential_concepts": ["prior", "likelihood"]}
    assert leakage_problems(leaky, [wiki]) == ["aim text contains every reference concept"]


def test_D_035_allowed_compile_sources_come_from_config() -> None:
    hosts = allowed_hosts()
    assert {"en.wikipedia.org", "simple.wikipedia.org"} <= hosts
    assert "openstax.org" not in hosts  # D-099: its terms forbid use in generative AI products
    srcs = [{"url": "https://en.wikipedia.org/wiki/X"}, {"url": "https://example.edu/y"}]
    assert unlisted_sources(srcs, hosts) == ["https://example.edu/y"]


def test_D_035_every_golden_aim_records_its_reference_sources() -> None:
    hosts = allowed_hosts()
    for name in ("aims.jsonl", "heldout_aims.jsonl", "unseen_aims.jsonl", "dev_aims.jsonl"):
        for case in _load(name):
            refs = case.get("reference_sources")
            assert refs, case["id"]
            for r in refs:
                assert r["title"] and r["url"].startswith("https://"), case["id"]
                assert r["coverage"] in {"concepts", "course", "partial"}, case["id"]
                assert r["checked"].startswith("2026-"), case["id"]
                # a reference on an allowed compile host would block that source for the aim
                assert r["url"].split("/")[2] not in hosts, case["id"]


def test_D_035_no_golden_aim_names_all_its_references() -> None:
    for name in ("aims.jsonl", "heldout_aims.jsonl", "unseen_aims.jsonl", "dev_aims.jsonl"):
        for case in _load(name):
            assert leakage_problems(case, []) == [], case["id"]
