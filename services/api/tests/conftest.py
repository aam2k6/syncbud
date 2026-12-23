from __future__ import annotations

import uuid
from collections.abc import Iterator

import fakeredis
import pytest
from fastapi.testclient import TestClient
from syncbud_api.db import InMemoryUserRepository
from syncbud_api.main import create_app
from syncbud_api.settings import Settings
from syncbud_core.profile.store import InMemoryProfileStore
from syncbud_core.profiler.cache import InMemoryHobbyCache
from syncbud_core.store import InMemoryLearningStore
from syncbud_core.testing import FakeKernels

SECRET = "test-secret-0123456789-0123456789-abcdef"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        env="test",
        database_url="postgresql+asyncpg://unused/unused",
        redis_url="redis://unused",
        guest_token_secret=SECRET,
        guest_token_ttl_days=30,
        stream_ticket_ttl_s=60,
        web_origins=("http://localhost:3000",),
    )


@pytest.fixture
def users() -> InMemoryUserRepository:
    return InMemoryUserRepository()


@pytest.fixture
def redis_server() -> fakeredis.FakeServer:
    return fakeredis.FakeServer()


@pytest.fixture
def redis(redis_server: fakeredis.FakeServer) -> fakeredis.FakeAsyncRedis:
    return fakeredis.FakeAsyncRedis(server=redis_server)


@pytest.fixture
def redis_sync(redis_server: fakeredis.FakeServer) -> fakeredis.FakeRedis:
    """A synchronous view of the same fake server, for assertions outside the app's loop."""
    return fakeredis.FakeRedis(server=redis_server)


class FakeJobs:
    def __init__(self) -> None:
        self.compiled: list[uuid.UUID] = []
        self.resolving: list[tuple[uuid.UUID, uuid.UUID, str, str]] = []
        self.deepening: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID]] = []
        self.picked: list[str | None] = []

    async def compile(self, aim_id: uuid.UUID) -> None:
        self.compiled.append(aim_id)

    async def resolve_hobby(
        self,
        user_id: uuid.UUID,
        hobby_id: uuid.UUID,
        text: str,
        category: str,
        qid: str | None = None,
    ) -> None:
        self.resolving.append((user_id, hobby_id, text, category))
        self.picked.append(qid)

    async def deepen_hobby(
        self, user_id: uuid.UUID, hobby_id: uuid.UUID, node_id: uuid.UUID
    ) -> None:
        self.deepening.append((user_id, hobby_id, node_id))


@pytest.fixture
def store() -> InMemoryLearningStore:
    return InMemoryLearningStore()


@pytest.fixture
def profiles() -> InMemoryProfileStore:
    return InMemoryProfileStore()


@pytest.fixture
def hobby_cache() -> InMemoryHobbyCache:
    return InMemoryHobbyCache()


@pytest.fixture
def jobs() -> FakeJobs:
    return FakeJobs()


@pytest.fixture
def client(
    settings: Settings,
    users: InMemoryUserRepository,
    redis: fakeredis.FakeAsyncRedis,
    store: InMemoryLearningStore,
    jobs: FakeJobs,
    profiles: InMemoryProfileStore,
    hobby_cache: InMemoryHobbyCache,
) -> Iterator[TestClient]:
    app = create_app(
        settings,
        users=users,
        redis=redis,
        store=store,
        kernels=FakeKernels(),
        jobs=jobs,
        profiles=profiles,
        hobby_cache=hobby_cache,
        stream_once=True,
    )
    with TestClient(app) as c:
        yield c


@pytest.fixture
def token(client: TestClient) -> str:
    body = client.post("/v1/sessions").json()
    return str(body["token"])


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
