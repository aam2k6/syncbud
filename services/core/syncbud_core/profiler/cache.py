"""FR-INT-4: hobby nodes and Hobby Schemas cached globally by Wikidata item and depth, and
refreshed after 30 days. A stale schema is still returned (marked stale) so a learner never
waits for a refresh; the caller queues the refresh."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

REFRESH_AFTER = timedelta(days=30)
_CATEGORY_NS = uuid.UUID("6f1c3c1e-8f0e-4b1a-9a57-5d2f0c9b8a11")


def category_node_id(category: str) -> uuid.UUID:
    """L0 nodes have no Wikidata item: a fixed id per onboarding category makes them global."""
    return uuid.uuid5(_CATEGORY_NS, f"category:{category}")


@dataclass(slots=True)
class HobbyNode:
    id: uuid.UUID
    label: str
    depth: int
    qid: str | None = None
    description: str = ""
    parent_id: uuid.UUID | None = None
    source_urls: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class CachedSchema:
    id: uuid.UUID
    node_id: uuid.UUID
    version: int
    lean: bool
    schema: dict[str, Any]
    fetched_at: datetime

    def stale(self, at: datetime | None = None) -> bool:
        return (at or datetime.now(UTC)) - self.fetched_at > REFRESH_AFTER


class HobbyCache(Protocol):
    async def node(self, qid: str, depth: int) -> HobbyNode | None: ...
    async def get_node(self, node_id: uuid.UUID) -> HobbyNode | None: ...
    async def put_node(self, n: HobbyNode) -> HobbyNode: ...
    async def children(self, node_id: uuid.UUID) -> list[HobbyNode]: ...
    async def schema(self, node_id: uuid.UUID) -> CachedSchema | None: ...
    async def put_schema(
        self, node_id: uuid.UUID, schema: dict[str, Any], lean: bool, fetched_at: datetime
    ) -> CachedSchema: ...


class InMemoryHobbyCache:
    def __init__(self) -> None:
        self.nodes: dict[uuid.UUID, HobbyNode] = {}
        self.schemas: list[CachedSchema] = []

    async def node(self, qid: str, depth: int) -> HobbyNode | None:
        return next((n for n in self.nodes.values() if (n.qid, n.depth) == (qid, depth)), None)

    async def get_node(self, node_id: uuid.UUID) -> HobbyNode | None:
        return self.nodes.get(node_id)

    async def put_node(self, n: HobbyNode) -> HobbyNode:
        """Insert, or return the existing node for the same (qid, depth)."""
        if n.qid and (old := await self.node(n.qid, n.depth)):
            return old
        if n.id in self.nodes:
            return self.nodes[n.id]
        self.nodes[n.id] = n
        return n

    async def children(self, node_id: uuid.UUID) -> list[HobbyNode]:
        return [n for n in self.nodes.values() if n.parent_id == node_id]

    async def schema(self, node_id: uuid.UUID) -> CachedSchema | None:
        rows = [s for s in self.schemas if s.node_id == node_id]
        return max(rows, key=lambda s: (s.fetched_at, s.version), default=None)

    async def put_schema(
        self, node_id: uuid.UUID, schema: dict[str, Any], lean: bool, fetched_at: datetime
    ) -> CachedSchema:
        version = 1 + max((s.version for s in self.schemas if s.node_id == node_id), default=0)
        s = CachedSchema(uuid.uuid4(), node_id, version, lean, schema, fetched_at)
        self.schemas.append(s)
        return s


_NODE_COLS = "id, label, depth, wikidata_qid, description, parent_id, source_urls"


def _node(r: Any) -> HobbyNode:
    return HobbyNode(
        r.id, r.label, r.depth, r.wikidata_qid, r.description, r.parent_id, list(r.source_urls)
    )


class PostgresHobbyCache:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @classmethod
    def from_url(cls, url: str, pool_size: int = 5) -> PostgresHobbyCache:
        return cls(create_async_engine(url, pool_size=pool_size, pool_pre_ping=True))

    async def dispose(self) -> None:
        await self._engine.dispose()

    async def node(self, qid: str, depth: int) -> HobbyNode | None:
        async with self._engine.connect() as c:
            r = (
                await c.execute(
                    text(
                        f"SELECT {_NODE_COLS} FROM hobby_nodes "  # noqa: S608
                        "WHERE wikidata_qid = :q AND depth = :d"
                    ),
                    {"q": qid, "d": depth},
                )
            ).first()
        return _node(r) if r else None

    async def get_node(self, node_id: uuid.UUID) -> HobbyNode | None:
        async with self._engine.connect() as c:
            r = (
                await c.execute(
                    text(f"SELECT {_NODE_COLS} FROM hobby_nodes WHERE id = :id"),  # noqa: S608
                    {"id": node_id},
                )
            ).first()
        return _node(r) if r else None

    async def put_node(self, n: HobbyNode) -> HobbyNode:
        """Insert, or return the existing node for the same (qid, depth): two learners
        adding the same hobby at once share one node."""
        async with self._engine.begin() as c:
            r = (
                await c.execute(
                    text(
                        "INSERT INTO hobby_nodes (id, wikidata_qid, label, description, depth, "
                        "parent_id, source_urls) VALUES (:id, :q, :l, :d, :dep, :p, "
                        "CAST(:s AS jsonb)) ON CONFLICT DO NOTHING RETURNING id"
                    ),
                    {
                        "id": n.id,
                        "q": n.qid,
                        "l": n.label[:120],
                        "d": n.description[:280],
                        "dep": n.depth,
                        "p": n.parent_id,
                        "s": json.dumps(n.source_urls),
                    },
                )
            ).first()
        if r is not None:
            return n
        # the same (qid, depth), or the same fixed id (category nodes, `category_node_id`)
        old = await self.node(n.qid, n.depth) if n.qid else await self.get_node(n.id)
        if old is None:
            raise RuntimeError(f"hobby node {n.id} conflicted but cannot be read back")
        return old

    async def children(self, node_id: uuid.UUID) -> list[HobbyNode]:
        async with self._engine.connect() as c:
            rows = await c.execute(
                text(
                    f"SELECT {_NODE_COLS} FROM hobby_nodes WHERE parent_id = :id "  # noqa: S608
                    "ORDER BY created_at, id"
                ),
                {"id": node_id},
            )
            return [_node(r) for r in rows]

    async def schema(self, node_id: uuid.UUID) -> CachedSchema | None:
        async with self._engine.connect() as c:
            r = (
                await c.execute(
                    text(
                        "SELECT id, hobby_node_id, version, lean, schema, fetched_at "
                        "FROM hobby_schemas WHERE hobby_node_id = :id "
                        "ORDER BY fetched_at DESC, version DESC LIMIT 1"
                    ),
                    {"id": node_id},
                )
            ).first()
        return CachedSchema(r[0], r[1], r[2], r[3], r[4], r[5]) if r else None

    async def put_schema(
        self, node_id: uuid.UUID, schema: dict[str, Any], lean: bool, fetched_at: datetime
    ) -> CachedSchema:
        sid = uuid.uuid4()
        async with self._engine.begin() as c:
            # lock the node row so concurrent writers get distinct versions
            await c.execute(
                text("SELECT 1 FROM hobby_nodes WHERE id = :id FOR UPDATE"), {"id": node_id}
            )
            version = (
                await c.execute(
                    text(
                        "SELECT COALESCE(MAX(version), 0) + 1 FROM hobby_schemas "
                        "WHERE hobby_node_id = :id"
                    ),
                    {"id": node_id},
                )
            ).scalar_one()
            await c.execute(
                text(
                    "INSERT INTO hobby_schemas (id, hobby_node_id, version, lean, schema, "
                    "fetched_at) VALUES (:id, :n, :v, :l, CAST(:s AS jsonb), :f)"
                ),
                {
                    "id": sid,
                    "n": node_id,
                    "v": version,
                    "l": lean,
                    "s": json.dumps(schema, ensure_ascii=False),
                    "f": fetched_at,
                },
            )
        return CachedSchema(sid, node_id, int(version), lean, schema, fetched_at)


async def scenario(cache: HobbyCache, qid: str) -> None:
    """Shared by the unit test (in-memory) and the integration test (Postgres)."""
    root = await cache.put_node(HobbyNode(category_node_id("games"), "games", 0))
    same_root = await cache.put_node(HobbyNode(category_node_id("games"), "games", 0))
    assert same_root.id == root.id
    chess = await cache.put_node(HobbyNode(uuid.uuid4(), "Chess", 1, qid, "a game", root.id))
    # FR-INT-4: the second learner's hobby is the same cached node
    again = await cache.put_node(HobbyNode(uuid.uuid4(), "chess", 1, qid, "", root.id))
    assert again.id == chess.id and (await cache.node(qid, 1)) == chess
    assert await cache.node(qid, 2) is None
    kid = await cache.put_node(HobbyNode(uuid.uuid4(), "Openings", 2, None, "", chess.id))
    free = await cache.put_node(HobbyNode(uuid.uuid4(), "Openings", 2, None, "", chess.id))
    assert kid.id != free.id  # free-text and category nodes are not deduplicated by QID
    assert {n.label for n in await cache.children(chess.id)} == {"Openings"}
    assert await cache.schema(chess.id) is None
    old = datetime.now(UTC) - timedelta(days=31)
    s1 = await cache.put_schema(chess.id, {"elements": ["lean"]}, True, old)
    got = await cache.schema(chess.id)
    assert got is not None and got.version == 1 and got.lean and got.stale()
    s2 = await cache.put_schema(chess.id, {"elements": ["full"]}, False, datetime.now(UTC))
    got = await cache.schema(chess.id)
    assert got is not None and (got.id, got.version) == (s2.id, 2) and s1.id != s2.id
    assert got.schema == {"elements": ["full"]} and not got.lean and not got.stale()
