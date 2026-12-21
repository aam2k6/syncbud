"""ARQ worker (SRS 10.2). M0 has only a `ping` job; real jobs arrive from M1."""

from __future__ import annotations

import os
from typing import Any, ClassVar

import structlog
from arq.connections import RedisSettings

log = structlog.get_logger()


async def ping(ctx: dict[str, Any]) -> str:
    log.info("worker.ping", job_id=ctx.get("job_id"))
    return "pong"


async def startup(ctx: dict[str, Any]) -> None:
    log.info("worker.started")


class WorkerSettings:
    functions: ClassVar[list[Any]] = [ping]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
    health_check_interval = 10
    # FR-INT-10: at most 2 LLM-backed jobs at a time; the pool is sized for that from M2.
    max_jobs = 4
