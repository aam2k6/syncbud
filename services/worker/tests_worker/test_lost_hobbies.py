"""D-128: a hobby whose lookup a reboot lost is looked up again."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import fakeredis
import pytest
from syncbud_core.profile.models import ProfileHobby, now
from syncbud_core.profile.store import InMemoryProfileStore
from syncbud_core.profiler.cache import category_node_id
from syncbud_worker.main import WorkerSettings, sweep_lost_hobbies


class _Redis(fakeredis.FakeAsyncRedis):
    def __init__(self) -> None:
        super().__init__()
        self.jobs: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    async def enqueue_job(self, name: str, *args: Any, **kw: Any) -> None:
        self.jobs.append((name, args, kw))
        await self.set(f"arq:job:{kw['_job_id']}", b"x")

    async def next_sweep(self, job_ended: bool = True) -> None:
        await self.delete("syncbud:sweep-lost-hobbies")
        if job_ended:
            for _, _, kw in self.jobs:
                await self.delete(f"arq:job:{kw['_job_id']}")


async def _waiting(**over: Any) -> tuple[_Redis, InMemoryProfileStore, ProfileHobby, Any]:
    store, redis, old = InMemoryProfileStore(), _Redis(), now() - timedelta(minutes=10)
    row: dict[str, Any] = {
        "node_path": [category_node_id("games")], "status": "resolving", "source": "onboarding",
        "created_at": old, "updated_at": old, "picked_qid": "Q718", **over,
    }  # fmt: skip
    h = ProfileHobby(uuid.uuid4(), uuid.uuid4(), "Chess", **row)
    await store.add_hobby(h)
    return redis, store, h, {"redis": redis, "profiles": store}


async def test_D_128_a_lost_lookup_is_queued_again_for_the_picked_item() -> None:
    redis, _, h, ctx = await _waiting()
    await redis.set(f"arq:result:hobby:{h.id}", b"x")
    assert await sweep_lost_hobbies(ctx) == 1
    name, args, kw = redis.jobs[0]
    assert (name, args) == (
        "resolve_hobby_job",
        (str(h.user_id), str(h.id), "Chess", "games", "Q718"),
    )
    assert kw == {"_job_id": f"hobby:{h.id}", "_defer_by": 120}
    assert not await redis.exists(f"arq:result:hobby:{h.id}")


async def test_D_128_a_lost_go_deeper_is_queued_again() -> None:
    path = [category_node_id("games"), uuid.uuid4(), uuid.uuid4()]
    redis, _, h, ctx = await _waiting(node_path=path)
    assert await sweep_lost_hobbies(ctx) == 1
    assert redis.jobs[0][:2] == ("deepen_hobby_job", (str(h.user_id), str(h.id), str(path[-1])))


@pytest.mark.parametrize(
    "over",
    [
        {"status": "ready"},
        {"status": "not_found"},
        {"removed_at": now()},
        {"updated_at": now()},
        {"created_at": now() - timedelta(days=8)},
    ],
)
async def test_D_128_other_hobbies_are_left_alone(over: dict[str, Any]) -> None:
    redis, _, _, ctx = await _waiting(**over)
    assert await sweep_lost_hobbies(ctx) == 0 and redis.jobs == []


async def test_D_128_a_hobby_with_a_job_is_left_alone_and_one_sweep_runs_at_a_time() -> None:
    redis, _, _, ctx = await _waiting()
    assert [await sweep_lost_hobbies(ctx), await sweep_lost_hobbies(ctx)] == [1, 0]
    await redis.next_sweep(job_ended=False)
    assert await sweep_lost_hobbies(ctx) == 0


async def test_D_128_at_most_three_times_a_day() -> None:
    redis, _, _, ctx = await _waiting()
    got = []
    for _ in range(5):
        got.append(await sweep_lost_hobbies(ctx))
        await redis.next_sweep()
    assert got == [1, 1, 1, 0, 0]


async def test_D_128_at_most_two_wait_in_the_queue() -> None:
    _, store, h, ctx = await _waiting()
    for i in range(4):
        await store.add_hobby(
            ProfileHobby(
                uuid.uuid4(),
                h.user_id,
                f"Hobby {i}",
                list(h.node_path),
                "resolving",
                "drawer",
                created_at=h.created_at,
                updated_at=h.updated_at,
            )
        )
    assert await sweep_lost_hobbies(ctx) == 2


async def test_D_128_no_sweep_on_recordings(monkeypatch: pytest.MonkeyPatch) -> None:
    _, _, _, ctx = await _waiting()
    monkeypatch.setenv("SYNCBUD_HTTP_CASSETTE", "/cassettes/http.json")
    assert await sweep_lost_hobbies(ctx) == 0


def test_D_128_the_sweep_runs_at_start_and_every_ten_minutes() -> None:
    (c,) = [c for c in WorkerSettings.cron_jobs if "lost_hobbies" in c.name]
    assert c.run_at_startup and len(c.minute) == 6
