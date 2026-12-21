"""Usage counters per hosted provider (NFR-COST-1). A provider is cut off at 80% of its
known free limit for the current window. Counts live in Redis so all workers share them."""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Protocol

CUTOFF = 0.8


class UsageStore(Protocol):
    async def incr(self, key: str, ttl_s: int) -> int: ...
    async def get(self, key: str) -> int: ...


class MemoryUsageStore:
    def __init__(self) -> None:
        self.counts: dict[str, int] = defaultdict(int)

    async def incr(self, key: str, ttl_s: int) -> int:
        self.counts[key] += 1
        return self.counts[key]

    async def get(self, key: str) -> int:
        return self.counts.get(key, 0)


class RedisUsageStore:
    def __init__(self, redis: object) -> None:
        self.redis = redis

    async def incr(self, key: str, ttl_s: int) -> int:
        r = self.redis
        pipe = r.pipeline()  # type: ignore[attr-defined]
        pipe.incr(key)
        pipe.expire(key, ttl_s, nx=True)
        n, _ = await pipe.execute()
        return int(n)

    async def get(self, key: str) -> int:
        v = await self.redis.get(key)  # type: ignore[attr-defined]
        return int(v or 0)


def window_key(provider: str, window: str, now: float | None = None) -> tuple[str, int]:
    t = int(now if now is not None else time.time())
    size = {"minute": 60, "day": 86_400}[window]
    return f"llm:usage:{provider}:{window}:{t // size}", size * 2
