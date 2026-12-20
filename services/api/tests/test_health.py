from __future__ import annotations

import fakeredis
from fastapi.testclient import TestClient


def test_healthz_ok(client: TestClient) -> None:
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "checks": {}}


def test_readyz_reports_dependencies(client: TestClient) -> None:
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json()["checks"] == {"postgres": "ok", "redis": "ok"}


def test_readyz_503_when_redis_down(client: TestClient, redis_server: fakeredis.FakeServer) -> None:
    redis_server.connected = False
    r = client.get("/readyz")
    assert r.status_code == 503
    assert r.json()["checks"]["redis"] == "fail"


def test_metrics_exposed(client: TestClient) -> None:
    client.get("/healthz")
    r = client.get("/metrics/")
    assert r.status_code == 200
    assert "syncbud_http_requests_total" in r.text
