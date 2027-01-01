"""Runtime configuration from environment variables (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Final

DEV_SECRET: Final = "dev-only-insecure-secret-change-me-0123456789"  # noqa: S105 - public dev default, refused outside local/test/ci


@dataclass(frozen=True, slots=True)
class Settings:
    env: str
    database_url: str
    redis_url: str
    guest_token_secret: str
    guest_token_ttl_days: int
    stream_ticket_ttl_s: int
    web_origins: tuple[str, ...]
    kernels_url: str = "http://kernels:8001"
    web_url: str = "http://localhost:3000"  # OAuth redirect target (the web callback page)

    @classmethod
    def from_env(cls) -> Settings:
        env = os.environ.get("SYNCBUD_ENV", "local")
        secret = os.environ.get("GUEST_TOKEN_SECRET", DEV_SECRET)
        if env not in {"local", "test", "ci"} and secret == DEV_SECRET:
            raise RuntimeError("GUEST_TOKEN_SECRET must be set outside local, test and ci")
        if len(secret) < 32:
            raise RuntimeError("GUEST_TOKEN_SECRET must be at least 32 characters")
        origins = os.environ.get("WEB_ORIGINS", "http://localhost:3000")
        return cls(
            env=env,
            database_url=os.environ.get(
                "DATABASE_URL", "postgresql+asyncpg://syncbud:syncbud@localhost:5432/syncbud"
            ),
            redis_url=os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
            guest_token_secret=secret,
            guest_token_ttl_days=int(os.environ.get("GUEST_TOKEN_TTL_DAYS", "30")),
            stream_ticket_ttl_s=int(os.environ.get("STREAM_TICKET_TTL_S", "60")),
            web_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
            kernels_url=os.environ.get("KERNELS_URL", "http://kernels:8001"),
            web_url=os.environ.get("SYNCBUD_WEB_URL", origins.split(",")[0].strip()).rstrip("/"),
        )
