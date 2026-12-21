"""FastAPI application factory for the SyncBud API gateway."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app
from redis.asyncio import Redis

from syncbud_api.db import PostgresUserRepository, UserRepository
from syncbud_api.logs import configure_logging
from syncbud_api.metrics import record_metrics
from syncbud_api.routes import health, onboarding, sessions, stream
from syncbud_api.settings import Settings

log = structlog.get_logger()


def create_app(
    settings: Settings | None = None,
    *,
    users: UserRepository | None = None,
    redis: Any = None,
    stream_once: bool = False,
) -> FastAPI:
    """Build the app. Tests pass in-memory `users` and a fake `redis`."""
    settings = settings or Settings.from_env()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owned_users = owned_redis = None
        if app.state.users is None:
            owned_users = PostgresUserRepository.from_url(settings.database_url)
            app.state.users = owned_users
        if app.state.redis is None:
            owned_redis = Redis.from_url(settings.redis_url)
            app.state.redis = owned_redis
        log.info("api.started", env=settings.env)
        yield
        if owned_users is not None:
            await owned_users.dispose()
        if owned_redis is not None:
            await owned_redis.aclose()

    app = FastAPI(title="SyncBud API", version="0.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.users = users
    app.state.redis = redis
    app.state.stream_once = stream_once

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.web_origins),
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        allow_credentials=False,
    )
    app.middleware("http")(record_metrics)
    for router in (health.router, sessions.router, stream.router, onboarding.router):
        app.include_router(router)
    app.mount("/metrics", make_asgi_app())
    return app


def app() -> FastAPI:
    """Entry point for `uvicorn --factory syncbud_api.main:app`."""
    return create_app()
