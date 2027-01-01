"""FastAPI application factory for the SyncBud API gateway."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app
from redis.asyncio import Redis
from syncbud_core.compiler.kernels import HttpKernelClient, KernelClient
from syncbud_core.profile.store import PostgresProfileStore, ProfileStore
from syncbud_core.profiler.cache import HobbyCache, PostgresHobbyCache
from syncbud_core.profiler.search import stop_lookups
from syncbud_core.retrieval.wikipedia import client as wikimedia_client
from syncbud_core.store import LearningStore, PostgresLearningStore

from syncbud_api import oauth
from syncbud_api.db import PostgresUserRepository, UserRepository
from syncbud_api.jobs import ArqEnqueuer, Enqueuer
from syncbud_api.logs import configure_logging
from syncbud_api.metrics import record_metrics
from syncbud_api.routes import aims, auth, health, hobbies, onboarding, sessions, stream, testing
from syncbud_api.settings import Settings

log = structlog.get_logger()


def create_app(
    settings: Settings | None = None,
    *,
    users: UserRepository | None = None,
    redis: Any = None,
    store: LearningStore | None = None,
    kernels: KernelClient | None = None,
    jobs: Enqueuer | None = None,
    profiles: ProfileStore | None = None,
    hobby_cache: HobbyCache | None = None,
    wiki_http: httpx.AsyncClient | None = None,
    oauth_providers: dict[str, oauth.Provider] | None = None,
    oauth_http: httpx.AsyncClient | None = None,
    stream_once: bool = False,
) -> FastAPI:
    """Build the app. Tests pass in-memory `users` and a fake `redis`."""
    settings = settings or Settings.from_env()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        owned_users = owned_redis = None
        owned: list[Any] = []
        if app.state.store is None:
            app.state.store = PostgresLearningStore.from_url(settings.database_url)
            owned.append(app.state.store.dispose)
        if app.state.profiles is None:
            app.state.profiles = PostgresProfileStore.from_url(settings.database_url)
            owned.append(app.state.profiles.dispose)
        if app.state.hobby_cache is None:
            app.state.hobby_cache = PostgresHobbyCache.from_url(settings.database_url)
            owned.append(app.state.hobby_cache.dispose)
        if app.state.wiki_http is None:
            app.state.wiki_http = wikimedia_client()
            owned.append(app.state.wiki_http.aclose)
        if app.state.kernels is None:
            app.state.kernels = HttpKernelClient(settings.kernels_url)
            owned.append(app.state.kernels.aclose)
        if app.state.jobs is None:
            app.state.jobs = await ArqEnqueuer.connect(settings.redis_url)
            owned.append(app.state.jobs.aclose)
        if app.state.oauth_http is None:
            app.state.oauth_http = httpx.AsyncClient(timeout=15.0)
            owned.append(app.state.oauth_http.aclose)
        if app.state.users is None:
            owned_users = PostgresUserRepository.from_url(settings.database_url)
            app.state.users = owned_users
        if app.state.redis is None:
            owned_redis = Redis.from_url(settings.redis_url)
            app.state.redis = owned_redis
        log.info("api.started", env=settings.env)
        yield
        await stop_lookups()  # they use the clients closed below
        for close in owned:
            await close()
        if owned_users is not None:
            await owned_users.dispose()
        if owned_redis is not None:
            await owned_redis.aclose()

    app = FastAPI(title="SyncBud API", version="0.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.users = users
    app.state.redis = redis
    app.state.store = store
    app.state.kernels = kernels
    app.state.jobs = jobs
    app.state.profiles = profiles
    app.state.hobby_cache = hobby_cache
    app.state.wiki_http = wiki_http
    app.state.oauth = (
        oauth_providers if oauth_providers is not None else oauth.providers_from_env(settings.env)
    )
    app.state.oauth_http = oauth_http
    app.state.stream_once = stream_once

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.web_origins),
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        allow_credentials=False,
    )
    app.middleware("http")(record_metrics)
    for router in (
        health.router,
        sessions.router,
        stream.router,
        onboarding.router,
        aims.router,
        hobbies.router,
        auth.router,
    ):
        app.include_router(router)
    if os.environ.get("SYNCBUD_E2E_ANSWER_KEY") == "1":
        if settings.env not in testing.ALLOWED_ENVS:
            raise RuntimeError("SYNCBUD_E2E_ANSWER_KEY is only allowed in local, test and ci")
        app.include_router(testing.router)
    app.mount("/metrics", make_asgi_app())
    return app


def app() -> FastAPI:
    """Entry point for `uvicorn --factory syncbud_api.main:app`."""
    return create_app()
