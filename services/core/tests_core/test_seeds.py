from __future__ import annotations

import pathlib

import pytest
from syncbud_core.compiler.families import RULES
from syncbud_core.compiler.seeds import (
    AimSeed,
    SeedFileError,
    hosted_has_room,
    load_seeds,
    needs_compile,
    parse_seeds,
    tier,
)
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.llm.usage import MemoryUsageStore, window_key
from syncbud_core.prompts import VERSIONS
from syncbud_core.testing import FakeLLM

SEEDS = pathlib.Path(__file__).parents[3] / "data/seeds/aim_seeds.yaml"


def test_ADR_009_seed_file_is_valid_and_covers_the_domains() -> None:
    seeds = load_seeds(SEEDS)
    assert len(seeds) >= 30
    domains = {s.domain for s in seeds}
    for d in ("algorithms", "data structures", "probability", "operating systems", "databases"):
        assert d in domains
    assert {"physics", "chemistry"} <= domains
    phrasings = [p.lower() for s in seeds for p in s.phrasings]
    assert len(phrasings) == len(set(phrasings)), "a phrasing appears under two seeds"


@pytest.mark.parametrize(
    "doc",
    [
        {},
        {"seeds": [{"id": "Bad Id", "aim": "Recursion"}]},
        {"seeds": [{"id": "a", "aim": "Recursion"}, {"id": "a", "aim": "Heaps"}]},
        {"seeds": [{"id": "a", "aim": "see https://x.example"}]},
        {"seeds": [{"id": "a", "aim": "ok aim", "aliases": "not a list"}]},
        {"seeds": [{"id": "a", "aim": "x"}]},
    ],
)
def test_ADR_009_bad_seed_files_are_rejected(doc: object) -> None:
    with pytest.raises(SeedFileError):
        parse_seeds(doc)


def test_ADR_009_phrasings_dedupe_and_keep_the_aim_first() -> None:
    (s,) = parse_seeds({"seeds": [{"id": "a", "aim": "Heaps", "aliases": ["heap", "Heaps"]}]})
    assert s.phrasings == ("Heaps", "heap")


def test_ADR_009_tier_and_when_to_recompile() -> None:
    assert tier(["groq", "groq"]) == "hosted"
    assert tier(["local"]) == "local" and tier([]) == "local"
    assert tier(["groq", "local"]) == "mixed"
    seed = AimSeed("a", "Heaps", "ds")
    prov = {"tier": "local", "prompts": dict(VERSIONS), "phrasings": ["Heaps"], "rules": RULES}
    assert needs_compile(seed, None, "local") == "missing"
    assert needs_compile(seed, prov, "local") is None
    assert needs_compile(seed, prov, "hosted") == "upgrade local -> hosted"
    assert needs_compile(seed, {**prov, "tier": "hosted"}, "local") is None
    assert needs_compile(seed, {**prov, "prompts": {}}, "local") == "prompts changed"
    assert needs_compile(seed, {**prov, "rules": 0}, "local") == "rules changed"  # D-108
    assert needs_compile(seed, {**prov, "phrasings": ["x"]}, "local") == "seed text changed"


async def test_ADR_009_seeding_leaves_hosted_quota_to_learners() -> None:
    usage = MemoryUsageStore()
    groq = Provider("groq", "groq/test", True, rpm=10, rpd=100)
    r = Router(RouterConfig(Provider("local", "m", False), hosted=(groq,)), FakeLLM(), usage)
    assert await hosted_has_room(r, 0.5, now=0)
    key, ttl = window_key("groq", "day", 0)
    for _ in range(50):
        await usage.incr(key, ttl)
    assert not await hosted_has_room(r, 0.5, now=0)
    assert not await hosted_has_room(
        Router(RouterConfig(Provider("local", "m", False)), FakeLLM()), 0.5
    )
