from __future__ import annotations

import uuid
from typing import Any

import fakeredis
from syncbud_core.compiler.pipeline import Deps, canonical_key
from syncbud_core.compiler.seeds import AimSeed
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.retrieval.embed import HashEmbedder
from syncbud_core.store import InMemoryLearningStore
from syncbud_core.testing import FakeKernels, FakeLLM, ground
from syncbud_worker.main import WorkerSettings, run_compile
from syncbud_worker.seeds import seed_all

LOCAL = Provider("local", "ollama_chat/test", hosted=False)
GROQ = Provider("groq", "groq/test", hosted=True, rpd=1000)  # no minute window: no real waits
SEED = AimSeed("binary-search", "How binary search works", "algorithms", ("binary search",))


def deps_for(store: InMemoryLearningStore) -> Any:
    def make(router: Router, aim: Any, progress: Any = None) -> Deps:
        return Deps(router, HashEmbedder(), ground, FakeKernels(), store, progress)

    return make


async def test_ADR_009_seeds_compile_once_and_open_instantly_for_learners() -> None:
    store = InMemoryLearningStore()
    llm = FakeLLM()
    router = Router(RouterConfig(LOCAL), llm)
    report = await seed_all(store, router, deps_for(store), [SEED])
    assert report == {"binary-search": "compiled (missing)"}
    assert store.aims == {}  # the system aim is removed; the cached graph stays
    assert (await store.seed_provenance("binary-search") or {})["tier"] == "local"
    for phrasing in SEED.phrasings:
        (v,) = await HashEmbedder().embed([canonical_key(phrasing)])
        assert await store.lookup(v) is not None
    # second run keeps it
    assert await seed_all(store, router, deps_for(store), [SEED]) == {"binary-search": "kept"}
    # a learner typing an alias gets the cached map without any compile LLM calls
    llm.calls.clear()
    aim = await store.create_aim(uuid.uuid4(), "binary search", [])
    redis = fakeredis.FakeAsyncRedis()
    res = await run_compile(
        {"redis": redis}, store, lambda a, p: deps_for(store)(router, a, p), aim.id
    )
    assert res is not None and res.cached and res.status == "ready"
    assert "GraphSkeleton" not in llm.calls


async def test_ADR_009_hosted_key_upgrades_local_seeds() -> None:
    store = InMemoryLearningStore()
    await seed_all(store, Router(RouterConfig(LOCAL), FakeLLM()), deps_for(store), [SEED])
    hosted = Router(RouterConfig(LOCAL, hosted=(GROQ,)), FakeLLM())
    report = await seed_all(store, hosted, deps_for(store), [SEED])
    assert report == {"binary-search": "compiled (upgrade local -> hosted)"}
    prov = await store.seed_provenance("binary-search")
    assert prov is not None and prov["tier"] == "hosted" and prov["providers"] == ["groq"]
    assert await seed_all(store, hosted, deps_for(store), [SEED]) == {"binary-search": "kept"}


async def test_ADR_009_budget_failures_and_filters() -> None:
    store = InMemoryLearningStore()
    other = AimSeed("heaps", "Heaps and priority queues", "data structures")
    refuse = Router(RouterConfig(LOCAL), FakeLLM(safety="refuse"))
    report = await seed_all(store, refuse, deps_for(store), [SEED, other])
    assert report == {"binary-search": "failed (refused)", "heaps": "failed (refused)"}
    ok = Router(RouterConfig(LOCAL), FakeLLM())
    deferred = await seed_all(store, ok, deps_for(store), [SEED, other], budget_s=-1)
    assert set(deferred.values()) == {"deferred (time budget)"}
    only = await seed_all(store, ok, deps_for(store), [SEED, other], only={"heaps"})
    assert only == {"heaps": "compiled (missing)"}
    forced = await seed_all(store, ok, deps_for(store), [other], force=True)
    assert forced == {"heaps": "compiled (forced)"}


def test_ADR_009_nightly_cron_is_registered() -> None:
    names = [getattr(c, "name", "") for c in WorkerSettings.cron_jobs]
    assert any("seed_aims_job" in n for n in names)
