"""ARQ worker, compile role (SRS 10.2, D-010): compiles aims with the LLM router.

Heavy models live in the retrieval role (retrieval.py); this role reaches them through the
retrieval queue, so it stays small (LiteLLM + LangGraph).
"""

from __future__ import annotations

import os
import uuid
from typing import Any, ClassVar

import structlog
from arq import cron, func
from syncbud_core import events
from syncbud_core.compiler.kernels import HttpKernelClient
from syncbud_core.compiler.pipeline import CompileResult, Deps, compile_aim
from syncbud_core.llm import Router
from syncbud_core.llm.config import from_env
from syncbud_core.llm.factory import transport_from_env
from syncbud_core.llm.usage import RedisUsageStore
from syncbud_core.store import LearningStore, PostgresLearningStore

from .queues import QueueEmbedder, QueueGrounder, arq_redis_settings
from .seeds import SEED_JOB_TIMEOUT_S, seed_aims_job

log = structlog.get_logger()


async def ping(ctx: dict[str, Any]) -> str:
    log.info("worker.ping", job_id=ctx.get("job_id"))
    return "pong"


async def run_compile(
    ctx: dict[str, Any], store: LearningStore, deps_for: Any, aim_id: uuid.UUID
) -> CompileResult | None:
    """Shared by the job and tests: status updates, progress events, saving the result."""
    aim = await store.get_aim(aim_id)
    if aim is None:
        log.warning("compile.unknown_aim", aim_id=str(aim_id))
        return None
    redis = ctx["redis"]
    last = {"stage": "queued"}

    async def progress(stage: str, message: str, n: int) -> None:
        last["stage"] = stage
        await events.publish(redis, aim.user_id, events.compile_progress(aim.id, stage, message, n))

    await store.set_aim_status(aim.id, "compiling")
    await store.record_job(aim.id, "running", "queued", None, [])
    try:
        deps = deps_for(aim, progress)
        # ADR-008: read the learner's consent at compile time; off by default.
        deps.notes_to_hosted = await store.notes_to_hosted(aim.user_id)
        result = await compile_aim(deps, aim.text, aim.upload_ids)
    except Exception as exc:
        log.exception("compile.crashed", aim_id=str(aim.id))
        result = CompileResult("failed", "Something went wrong while compiling. Please try again.")
        await store.record_job(aim.id, "failed", last["stage"], type(exc).__name__, [])
    if result.status in ("ready", "partial") and result.graph is not None:
        await store.save_compiled(
            aim.id,
            {
                "graph": result.graph,
                "items": result.items,
                "aim_type": result.aim_type,
                "status": result.status,
                "message": result.message,
            },
            None if result.cached or result.preparing else result.key_vector,
        )
        await store.record_job(aim.id, "done", result.status, None, result.notes)
    else:
        await store.set_aim_status(aim.id, result.status, result.message, result.aim_type)
        await store.record_job(
            aim.id,
            "failed" if result.status == "failed" else "done",
            result.status,
            None,
            result.notes,
        )
    n = len(result.graph["concepts"]) if result.graph else 0
    await progress(result.status, result.message or "Your concept map is ready", n)
    return result


def compile_deps(ctx: dict[str, Any]) -> Any:
    """(router, aim) -> Deps for this worker: queues to the retrieval role, the shared cache."""

    def make(router: Router, aim: Any, progress: Any = None) -> Deps:
        return Deps(
            router=router,
            embedder=QueueEmbedder(ctx["redis"]),
            grounder=QueueGrounder(ctx["redis"], aim.id, aim.user_id),
            kernels=ctx["kernels"],
            cache=ctx["store"],
            progress=progress,
        )

    return make


async def compile_aim_job(ctx: dict[str, Any], aim_id: str) -> str:
    store: LearningStore = ctx["store"]
    make = compile_deps(ctx)

    def deps_for(aim: Any, progress: Any) -> Deps:
        return make(ctx["router"], aim, progress)  # type: ignore[no-any-return]

    result = await run_compile(ctx, store, deps_for, uuid.UUID(aim_id))
    return result.status if result else "missing"


async def startup(ctx: dict[str, Any]) -> None:
    config = from_env()
    ctx["store"] = PostgresLearningStore.from_url(
        os.environ.get(
            "DATABASE_URL", "postgresql+asyncpg://syncbud:syncbud@localhost:5432/syncbud"
        )
    )
    ctx["router"] = Router(config, transport_from_env(config), RedisUsageStore(ctx["redis"]))
    ctx["kernels"] = HttpKernelClient(os.environ.get("KERNELS_URL", "http://kernels:8001"))
    log.info("worker.started", role="compile", hosted=[p.name for p in config.hosted])


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["store"].dispose()
    await ctx["kernels"].aclose()


class WorkerSettings:
    functions: ClassVar[list[Any]] = [
        ping,
        compile_aim_job,
        func(seed_aims_job, timeout=SEED_JOB_TIMEOUT_S),  # `make seed-aims`
    ]
    # ADR-009: nightly aim seeds at 03:00 UTC, one seed at a time within a time budget.
    cron_jobs: ClassVar[list[Any]] = [
        cron(seed_aims_job, hour={3}, minute={0}, timeout=SEED_JOB_TIMEOUT_S, unique=True)
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = arq_redis_settings()
    health_check_interval = 10
    max_jobs = 2  # FR-INT-10: at most 2 LLM-backed jobs at a time
    job_timeout = 1800  # CPU-only local model; progress is streamed throughout (NFR-PERF-2)
    max_tries = 1
