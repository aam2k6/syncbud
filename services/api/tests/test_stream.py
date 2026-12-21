from __future__ import annotations

import json
from typing import cast

import fakeredis
from fastapi.testclient import TestClient
from syncbud_api.tickets import PREFIX

from .conftest import bearer


def _ticket(client: TestClient, token: str) -> str:
    r = client.post("/v1/stream-tickets", headers=bearer(token))
    assert r.status_code == 201
    return str(r.json()["ticket"])


def test_FR_ONB_2_stream_ticket_requires_bearer(client: TestClient) -> None:
    assert client.post("/v1/stream-tickets").status_code == 401


def test_FR_ONB_2_stream_opens_with_ticket_and_sends_agui_event(
    client: TestClient, token: str
) -> None:
    ticket = _ticket(client, token)
    with client.stream("GET", f"/v1/stream?ticket={ticket}") as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        data_lines = [ln for ln in r.iter_lines() if ln.startswith("data:")]
    event = json.loads(data_lines[0].removeprefix("data:").strip())
    assert event["type"] == "CUSTOM"
    assert event["name"] == "syncbud.stream_ready"


def test_FR_ONB_2_stream_ticket_is_single_use(client: TestClient, token: str) -> None:
    ticket = _ticket(client, token)
    with client.stream("GET", f"/v1/stream?ticket={ticket}") as r:
        assert r.status_code == 200
        list(r.iter_lines())
    assert client.get(f"/v1/stream?ticket={ticket}").status_code == 401


def test_FR_ONB_2_stream_ticket_expires_after_60s(
    client: TestClient, token: str, redis_sync: fakeredis.FakeRedis
) -> None:
    ticket = _ticket(client, token)
    ttl = cast(int, redis_sync.ttl(PREFIX + ticket))  # the sync client returns an int
    assert 0 < ttl <= 60


def test_unknown_ticket_is_rejected(client: TestClient) -> None:
    assert client.get("/v1/stream?ticket=tkt_nope").status_code == 401
