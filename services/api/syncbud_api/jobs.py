"""Enqueue background jobs (ARQ). Tests pass a fake."""

from __future__ import annotations

import uuid
from typing import Any, Protocol


class Enqueuer(Protocol):
    async def compile(self, aim_id: uuid.UUID) -> None: ...


class ArqEnqueuer:
    def __init__(self, pool: Any) -> None:
        self.pool = pool

    @classmethod
    async def connect(cls, redis_url: str) -> ArqEnqueuer:
        from arq import create_pool
        from arq.connections import RedisSettings

        return cls(await create_pool(RedisSettings.from_dsn(redis_url)))

    async def compile(self, aim_id: uuid.UUID) -> None:
        await self.pool.enqueue_job("compile_aim_job", str(aim_id), _job_id=f"compile:{aim_id}")

    async def aclose(self) -> None:
        await self.pool.aclose()
