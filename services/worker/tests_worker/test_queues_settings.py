"""D-029: the workers survive one slow Redis connect."""

import pytest
from syncbud_worker.queues import arq_redis_settings


def test_D_029_redis_connect_waits_and_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    s = arq_redis_settings()
    assert (s.host, s.conn_timeout, s.retry_on_timeout) == ("redis", 5, True)
