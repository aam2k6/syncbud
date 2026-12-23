"""GET /v1/hobbies/search over HTTP (FR-HOB-3)."""

from __future__ import annotations

from collections.abc import Iterator

import fakeredis
import httpx
import pytest
from fastapi.testclient import TestClient
from syncbud_api.db import InMemoryUserRepository
from syncbud_api.main import create_app
from syncbud_api.settings import Settings
from syncbud_core.store import InMemoryLearningStore
from syncbud_core.testing import FakeKernels

from .conftest import FakeJobs, bearer


@pytest.fixture
def search_client(settings: Settings) -> Iterator[TestClient]:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"search": [{"id": "Q42", "label": "kite flying", "description": "hobby"}]}
        )

    app = create_app(
        settings,
        users=InMemoryUserRepository(),
        redis=fakeredis.FakeAsyncRedis(),
        store=InMemoryLearningStore(),
        kernels=FakeKernels(),
        jobs=FakeJobs(),
        wiki_http=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        stream_once=True,
    )
    with TestClient(app) as c:
        yield c


def test_FR_HOB_3_search_lists_seeds_then_wikidata(search_client: TestClient) -> None:
    token = search_client.post("/v1/sessions").json()["token"]
    r = search_client.get(
        "/v1/hobbies/search",
        params={"q": "kite", "category": "something_else"},
        headers=bearer(token),
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["partial"] is False and body["query"] == "kite"
    assert body["results"] == [
        {"qid": "Q42", "label": "Kite flying", "description": "hobby", "seed": False}
    ]
    assert search_client.get("/v1/hobbies/search?q=x").status_code == 401
