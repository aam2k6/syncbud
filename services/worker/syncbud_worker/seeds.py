"""Aim seeds job (ADR-009): pre-compile common aims into the shared aim-graph cache.

Runs nightly (ARQ cron in the compile worker) and on demand (`make seed-aims`). Seeds are
compiled one at a time inside a time budget, so the compile worker's second slot stays free
for learners; whatever is left carries over to the next night. Each seed uses the best
available tier: the hosted tier while it has room within SEED_HOSTED_SHARE of its daily
free limits (the rest is kept for learners), otherwise the local model.
"""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Callable
from typing import Any

import structlog
from syncbud_core.compiler.pipeline import Deps, canonical_key, compile_aim
from syncbud_core.compiler.seeds import (
    SYSTEM_USER_ID,
    AimSeed,
    hosted_has_room,
    load_seeds,
    local_only,
    needs_compile,
    provenance,
    recording,
)
from syncbud_core.llm import Router
from syncbud_core.store import LearningStore

log = structlog.get_logger()

SEEDS_PATH = os.environ.get("SYNCBUD_AIM_SEEDS", "data/seeds/aim_seeds.yaml")
SEED_HOSTED_SHARE = float(os.environ.get("SYNCBUD_SEED_HOSTED_SHARE", "0.5"))
SEED_BUDGET_S = float(os.environ.get("SYNCBUD_SEED_BUDGET_S", str(4 * 3600)))
SEED_JOB_TIMEOUT_S = int(SEED_BUDGET_S + 3600)  # budget + one compile still running

DepsFor = Callable[[Router, Any], Deps]  # (router, aim) -> Deps without cache


async def seed_once(
    store: LearningStore,
    router: Router,
    deps_for: DepsFor,
    seed: AimSeed,
    *,
    force: bool = False,
) -> str:
    """Compile one seed if needed. Returns what happened (for the job report)."""
    use_hosted = bool(router.config.hosted) and await hosted_has_room(router, SEED_HOSTED_SHARE)
    available = "hosted" if use_hosted else "local"
    prov = await store.seed_provenance(seed.id)
    why = "forced" if force else needs_compile(seed, prov, available)
    if why is None:
        return "kept"
    rec = recording(router) if use_hosted else local_only(router)
    aim = await store.create_aim(uuid.UUID(SYSTEM_USER_ID), seed.aim, [])
    try:
        deps = deps_for(rec, aim)
        deps.cache = None  # never answer a seed from the cache it is refreshing
        result = await compile_aim(deps, seed.aim)
        if result.status != "ready" or result.graph is None:
            log.warning("seed.not_ready", seed=seed.id, status=result.status)
            return f"failed ({result.status})"
        vectors = await deps.embedder.embed([canonical_key(t) for t in seed.phrasings])
        keys = [(canonical_key(t), v) for t, v in zip(seed.phrasings, vectors, strict=True)]
        await store.put_seed(
            seed.id,
            keys,
            {"graph": result.graph, "items": result.items, "aim_type": result.aim_type},
            provenance(seed, rec.providers, router),
        )
        log.info("seed.compiled", seed=seed.id, reason=why, providers=sorted(set(rec.providers)))
        return f"compiled ({why})"
    finally:
        await store.delete_aim(aim.id)  # its retrieval rows cascade; the graph lives on


async def seed_all(
    store: LearningStore,
    router: Router,
    deps_for: DepsFor,
    seeds: list[AimSeed],
    *,
    budget_s: float = SEED_BUDGET_S,
    only: set[str] | None = None,
    force: bool = False,
) -> dict[str, str]:
    start = time.monotonic()
    report: dict[str, str] = {}
    for seed in seeds:
        if only and seed.id not in only:
            continue
        if time.monotonic() - start > budget_s:
            report[seed.id] = "deferred (time budget)"
            continue
        try:
            report[seed.id] = await seed_once(store, router, deps_for, seed, force=force)
        except Exception as exc:  # one bad seed never stops the rest
            log.exception("seed.crashed", seed=seed.id)
            report[seed.id] = f"error ({type(exc).__name__})"
    log.info("seed.run", **{k: v for k, v in report.items()})
    return report


async def seed_aims_job(
    ctx: dict[str, Any], only: list[str] | None = None, force: bool = False
) -> dict[str, str]:
    from .main import compile_deps

    seeds = load_seeds(SEEDS_PATH)
    return await seed_all(
        ctx["store"],
        ctx["router"],
        compile_deps(ctx),
        seeds,
        only=set(only) if only else None,
        force=force,
    )


async def _cli(argv: list[str] | None = None) -> int:
    """`make seed-aims`: run the seeding job once in this process (one-off container)."""
    import argparse
    import json

    from arq import create_pool

    from .main import WorkerSettings, compile_deps, shutdown, startup

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--only", default="", help="comma-separated seed ids")
    ap.add_argument("--force", action="store_true", help="recompile even if cached")
    ap.add_argument("--budget-s", type=float, default=SEED_BUDGET_S)
    a = ap.parse_args(argv)
    ctx: dict[str, Any] = {"redis": await create_pool(WorkerSettings.redis_settings)}
    await startup(ctx)
    try:
        report = await seed_all(
            ctx["store"],
            ctx["router"],
            compile_deps(ctx),
            load_seeds(SEEDS_PATH),
            budget_s=a.budget_s,
            only={s for s in a.only.split(",") if s} or None,
            force=a.force,
        )
    finally:
        await shutdown(ctx)
        await ctx["redis"].aclose()
    print(json.dumps(report, indent=2))
    return 0 if not any(v.startswith(("error", "failed")) for v in report.values()) else 1


if __name__ == "__main__":
    import asyncio

    raise SystemExit(asyncio.run(_cli()))
