"""FR-HOB-10: the nightly hobby pre-warm job, and `make prewarm` (one run now).

The work is in syncbud_core.profiler.prewarm. Here: the time budget, the ARQ job and the
one-off CLI. Progress goes to the log (job) or stdout (CLI) at least every 10 minutes.
"""

from __future__ import annotations

import os
from typing import Any

import structlog
from syncbud_core.compiler.seeds import local_only
from syncbud_core.profiler.pipeline import ProfilerDeps
from syncbud_core.profiler.prewarm import prewarm

log = structlog.get_logger()

PREWARM_BUDGET_S = float(os.environ.get("SYNCBUD_PREWARM_BUDGET_S", str(3 * 3600)))
PREWARM_JOB_TIMEOUT_S = int(PREWARM_BUDGET_S + 3600)  # budget + one seed still running


def local_deps(ctx: dict[str, Any]) -> ProfilerDeps:
    """Pre-warming uses the local model only: the hosted free tiers are kept for learners."""
    from .main import profiler_deps

    deps = profiler_deps(ctx)
    deps.router = local_only(deps.router)
    return deps


async def prewarm_hobbies_job(ctx: dict[str, Any]) -> dict[str, int]:
    counts = await prewarm(
        local_deps(ctx), PREWARM_BUDGET_S, report=lambda m: log.info("prewarm.progress", line=m)
    )
    return dict(counts)


async def _cli() -> int:
    import argparse

    from arq import create_pool

    from .main import WorkerSettings, shutdown, startup

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--budget-s", type=float, default=PREWARM_BUDGET_S)
    a = ap.parse_args()
    ctx: dict[str, Any] = {"redis": await create_pool(WorkerSettings.redis_settings)}
    await startup(ctx)
    try:
        counts = await prewarm(local_deps(ctx), a.budget_s)
    finally:
        await shutdown(ctx)
        await ctx["redis"].aclose()
    return 1 if counts.get("error") else 0


if __name__ == "__main__":
    import asyncio

    raise SystemExit(asyncio.run(_cli()))
