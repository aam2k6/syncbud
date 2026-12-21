"""ARQ worker, retrieval role (D-010): embeddings, reranking, uploads and Wikipedia.

Models are baked into the image (FASTEMBED_CACHE_PATH), so no download happens at runtime.
"""

from __future__ import annotations

import os
import pathlib
import uuid
from typing import Any, ClassVar

import structlog
from arq.connections import RedisSettings
from syncbud_core.llm.cassette import Cassette, CassetteHTTPTransport
from syncbud_core.retrieval import wikipedia
from syncbud_core.retrieval.embed import FastEmbedEmbedder, FastEmbedReranker
from syncbud_core.retrieval.grounding import ground, to_wire
from syncbud_core.store import PostgresLearningStore

from .queues import RETRIEVAL_QUEUE

log = structlog.get_logger()


async def embed_texts(ctx: dict[str, Any], texts: list[str]) -> list[list[float]]:
    return await ctx["embedder"].embed(texts[:256])  # type: ignore[no-any-return]


async def ground_aim(
    ctx: dict[str, Any], aim_id: str, user_id: str, aim: str, upload_ids: list[str]
) -> dict[str, Any]:
    g = await ground(
        ctx["store"],
        ctx["embedder"],
        ctx["reranker"],
        uuid.UUID(aim_id),
        uuid.UUID(user_id),
        aim,
        upload_ids,
        ctx["http"],
    )
    log.info("ground.done", aim_id=aim_id, passages=len(g.passages), sources=len(g.sources))
    return to_wire(g)


def http_transport() -> Any:
    path = os.environ.get("SYNCBUD_HTTP_CASSETTE")
    if not path:
        return None
    mode = os.environ.get("SYNCBUD_HTTP_CASSETTE_MODE", "replay")
    import httpx

    inner = None if mode == "replay" else httpx.AsyncHTTPTransport()
    return CassetteHTTPTransport(Cassette(pathlib.Path(path), mode), inner)  # type: ignore[arg-type]


async def startup(ctx: dict[str, Any]) -> None:
    cache = os.environ.get("FASTEMBED_CACHE_PATH")
    ctx["embedder"] = FastEmbedEmbedder(cache_dir=cache)
    ctx["reranker"] = FastEmbedReranker(cache_dir=cache)
    ctx["store"] = PostgresLearningStore.from_url(
        os.environ.get(
            "DATABASE_URL", "postgresql+asyncpg://syncbud:syncbud@localhost:5432/syncbud"
        ),
        pool_size=3,
    )
    ctx["http"] = wikipedia.client(http_transport())
    log.info("worker.started", role="retrieval")


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["store"].dispose()
    await ctx["http"].aclose()


class RetrievalWorkerSettings:
    functions: ClassVar[list[Any]] = [embed_texts, ground_aim]
    queue_name = RETRIEVAL_QUEUE
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
    health_check_interval = 10
    health_check_key = "syncbud:retrieval:health-check"
    max_jobs = 2
    job_timeout = 300
    max_tries = 1
