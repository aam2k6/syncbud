"""ARQ queue names and the adapters that let the compile role use the retrieval role (D-010)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from syncbud_core.compiler.pipeline import Grounding
from syncbud_core.retrieval.grounding import from_wire

COMPILE_QUEUE = "arq:queue"  # ARQ's default queue: the compile role
RETRIEVAL_QUEUE = "syncbud:retrieval"
EMBED_TIMEOUT_S = 120
GROUND_TIMEOUT_S = 300


def arq_redis_settings() -> Any:
    """ARQ's Redis settings (D-029): arq's 1 s connect timeout, without retry on timeout, let one
    slow connect on a busy host end the worker for good; allow 5 s and retry."""
    import os

    from arq.connections import RedisSettings

    s = RedisSettings.from_dsn(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
    s.conn_timeout, s.retry_on_timeout = 5, True
    return s


class QueueEmbedder:
    def __init__(self, redis: Any) -> None:
        self.redis = redis

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        job = await self.redis.enqueue_job("embed_texts", list(texts), _queue_name=RETRIEVAL_QUEUE)
        result: list[list[float]] = await job.result(timeout=EMBED_TIMEOUT_S, poll_delay=0.1)
        return result


class QueueGrounder:
    def __init__(self, redis: Any, aim_id: uuid.UUID, user_id: uuid.UUID) -> None:
        self.redis, self.aim_id, self.user_id = redis, aim_id, user_id

    async def __call__(self, aim: str, upload_ids: Sequence[str]) -> Grounding:
        job = await self.redis.enqueue_job(
            "ground_aim",
            str(self.aim_id),
            str(self.user_id),
            aim,
            list(upload_ids),
            _queue_name=RETRIEVAL_QUEUE,
        )
        wire: dict[str, Any] = await job.result(timeout=GROUND_TIMEOUT_S, poll_delay=0.2)
        return from_wire(wire)
