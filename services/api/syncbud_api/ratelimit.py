"""Fixed-window rate limits in Redis, per user and per IP (NFR-SEC-4)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Request, status

AIMS_PER_DAY = 20
LLM_CALLS_PER_HOUR = 60
UPLOADS_PER_DAY = 20


@dataclass(frozen=True, slots=True)
class Limit:
    name: str
    limit: int
    window_s: int
    noun: str  # what the learner reads


AIMS = Limit("aims", AIMS_PER_DAY, 86_400, "aims")
LLM = Limit("llm", LLM_CALLS_PER_HOUR, 3_600, "requests")
UPLOADS = Limit("uploads", UPLOADS_PER_DAY, 86_400, "uploads")
# each added hobby queues profiling (model calls): 10 in a profile, generous for edits
HOBBIES = Limit("hobbies", 30, 3_600, "added hobbies")
# typeahead: the web app debounces at 250 ms; this only stops scripted floods
SEARCH = Limit("hobby_search", 600, 3_600, "searches")


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _hit(redis: Any, key: str, window_s: int) -> int:
    pipe = redis.pipeline()
    pipe.incr(key)
    pipe.expire(key, window_s, nx=True)
    n, _ = await pipe.execute()
    return int(n)


async def enforce(request: Request, user_id: object, *limits: Limit) -> None:
    """Count one call against every limit, for the user and the IP. 429 if any is over."""
    redis = request.app.state.redis
    window_now = int(time.time())
    for lim in limits:
        bucket = window_now // lim.window_s
        for who in (f"u:{user_id}", f"ip:{client_ip(request)}"):
            n = await _hit(redis, f"rl:{lim.name}:{who}:{bucket}", lim.window_s)
            if n > lim.limit:
                retry = lim.window_s - window_now % lim.window_s
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    f"Limit reached: {lim.limit} {lim.noun} per "
                    f"{'day' if lim.window_s >= 86_400 else 'hour'}. Please try again later.",
                    headers={"Retry-After": str(retry)},
                )
