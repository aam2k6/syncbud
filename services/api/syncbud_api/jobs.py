"""Enqueue background jobs (ARQ). Tests pass a fake."""

from __future__ import annotations

import uuid
from typing import Any, Protocol


class Enqueuer(Protocol):
    async def compile(self, aim_id: uuid.UUID) -> None: ...
    async def resolve_hobby(
        self,
        user_id: uuid.UUID,
        hobby_id: uuid.UUID,
        text: str,
        category: str,
        qid: str | None = None,
    ) -> None: ...
    async def deepen_hobby(
        self, user_id: uuid.UUID, hobby_id: uuid.UUID, node_id: uuid.UUID
    ) -> None: ...


class ArqEnqueuer:
    def __init__(self, pool: Any) -> None:
        self.pool = pool

    @classmethod
    async def connect(cls, redis_url: str) -> ArqEnqueuer:
        from arq import create_pool
        from arq.connections import RedisSettings

        settings = RedisSettings.from_dsn(redis_url)
        settings.conn_timeout, settings.retry_on_timeout = 5, True  # D-029
        return cls(await create_pool(settings))

    async def compile(self, aim_id: uuid.UUID) -> None:
        await self.pool.enqueue_job("compile_aim_job", str(aim_id), _job_id=f"compile:{aim_id}")

    async def resolve_hobby(
        self,
        user_id: uuid.UUID,
        hobby_id: uuid.UUID,
        text: str,
        category: str,
        qid: str | None = None,
    ) -> None:
        await self.pool.enqueue_job(
            "resolve_hobby_job",
            str(user_id),
            str(hobby_id),
            text,
            category,
            qid,
            _job_id=f"hobby:{hobby_id}",
        )

    async def deepen_hobby(
        self, user_id: uuid.UUID, hobby_id: uuid.UUID, node_id: uuid.UUID
    ) -> None:
        await self.pool.enqueue_job(
            "deepen_hobby_job",
            str(user_id),
            str(hobby_id),
            str(node_id),
            _job_id=f"deepen:{hobby_id}:{node_id}",
        )

    async def aclose(self) -> None:
        await self.pool.aclose()
