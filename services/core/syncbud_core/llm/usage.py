"""Usage counters per hosted provider (NFR-COST-1). A provider is cut off at 80% of its
known free limit for the current window. Counts live in Redis so all workers share them."""

from __future__ import annotations

import asyncio
import datetime as dt
import fcntl
import json
import pathlib
import time
from collections import defaultdict
from typing import Protocol

CUTOFF = 0.8


class UsageStore(Protocol):
    async def incr(self, key: str, ttl_s: int) -> int: ...
    async def incrby(self, key: str, n: int, ttl_s: int) -> int: ...
    async def get(self, key: str) -> int: ...


class MemoryUsageStore:
    def __init__(self) -> None:
        self.counts: dict[str, int] = defaultdict(int)

    async def incr(self, key: str, ttl_s: int) -> int:
        return await self.incrby(key, 1, ttl_s)

    async def incrby(self, key: str, n: int, ttl_s: int) -> int:
        self.counts[key] += n
        return self.counts[key]

    async def get(self, key: str) -> int:
        return self.counts.get(key, 0)


class RedisUsageStore:
    def __init__(self, redis: object) -> None:
        self.redis = redis

    async def incr(self, key: str, ttl_s: int) -> int:
        return await self.incrby(key, 1, ttl_s)

    async def incrby(self, key: str, n: int, ttl_s: int) -> int:
        r = self.redis
        pipe = r.pipeline()  # type: ignore[attr-defined]
        pipe.incrby(key, n)
        pipe.expire(key, ttl_s, nx=True)
        n, _ = await pipe.execute()
        return int(n)

    async def get(self, key: str) -> int:
        v = await self.redis.get(key)  # type: ignore[attr-defined]
        return int(v or 0)


class FileUsageStore:
    """Daily counts in one JSON file per UTC date, shared by every process on the machine and
    kept across restarts (D-039, Akul). Minute counts stay in memory: they only pace one run."""

    def __init__(self, directory: pathlib.Path) -> None:
        self.dir = directory
        self.minute = MemoryUsageStore()

    def _path(self, key: str) -> pathlib.Path:
        day = int(key.rsplit(":", 1)[1])  # window_key's day index counts UTC days
        return self.dir / f"{dt.date(1970, 1, 1) + dt.timedelta(days=day)}.json"

    def _update(self, key: str, add: int) -> int:
        path = self._path(key)
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(path.with_suffix(".lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = json.loads(path.read_text()) if path.exists() else {}
            data[key] = int(data.get(key, 0)) + add
            if add:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
                tmp.replace(path)
            return int(data[key])

    async def incr(self, key: str, ttl_s: int) -> int:
        return await self.incrby(key, 1, ttl_s)

    async def incrby(self, key: str, n: int, ttl_s: int) -> int:
        if ":day:" not in key:
            return await self.minute.incrby(key, n, ttl_s)
        return await asyncio.to_thread(self._update, key, n)

    async def get(self, key: str) -> int:
        if ":day:" not in key:
            return await self.minute.get(key)
        return await asyncio.to_thread(self._update, key, 0)


def units_key(provider: str, now: float | None = None) -> tuple[str, int]:
    """The day's count of a provider's own units (tokens or neurons, D-061)."""
    return window_key(f"{provider}:units", "day", now)


def window_key(provider: str, window: str, now: float | None = None) -> tuple[str, int]:
    t = int(now if now is not None else time.time())
    size = {"minute": 60, "day": 86_400}[window]
    return f"llm:usage:{provider}:{window}:{t // size}", size * 2
