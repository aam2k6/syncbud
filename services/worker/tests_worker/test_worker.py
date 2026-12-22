from __future__ import annotations

from syncbud_worker.main import WorkerSettings, ping


async def test_ping_job_returns_pong() -> None:
    assert await ping({"job_id": "t"}) == "pong"


def test_worker_registers_ping_and_health_check() -> None:
    assert ping in WorkerSettings.functions
    assert WorkerSettings.health_check_interval <= 30
