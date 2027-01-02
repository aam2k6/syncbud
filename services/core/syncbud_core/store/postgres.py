"""Postgres implementation (migration 0002). pgvector values are passed as text literals
(`'[0.1,...]'::vector`), so no extra client library is needed."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from ..retrieval.chunking import Chunk
from ..retrieval.search import StoredChunk
from .models import (
    GAVE_UP,
    QUEUED_AGAIN,
    Aim,
    Concept,
    ConceptState,
    Evidence,
    Item,
    Lesson,
    Upload,
    concepts_from_graph,
    filled_fields,
    preparing_message,
)

CACHE_MATCH = 0.92


def vec(v: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(x):.6f}" for x in v) + "]"


def _j(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)


class PostgresLearningStore:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @classmethod
    def from_url(cls, url: str, pool_size: int = 5) -> PostgresLearningStore:
        return cls(
            create_async_engine(url, pool_size=pool_size, max_overflow=5, pool_pre_ping=True)
        )

    async def dispose(self) -> None:
        await self._engine.dispose()

    async def ping(self) -> bool:
        try:
            async with self._engine.connect() as c:
                await c.execute(text("SELECT 1"))
        except Exception:
            return False
        return True

    # ---- uploads ----------------------------------------------------------------------
    async def create_upload(
        self, user_id: uuid.UUID, filename: str, kind: str, content: bytes
    ) -> Upload:
        u = Upload(
            uuid.uuid4(),
            user_id,
            filename,
            kind,
            len(content),
            content,
            hashlib.sha256(content).hexdigest(),
        )
        async with self._engine.begin() as c:
            await c.execute(
                text(
                    "INSERT INTO uploads (id, user_id, filename, kind, size, content, sha256) "
                    "VALUES (:id, :u, :f, :k, :s, :c, :h)"
                ),
                {
                    "id": u.id,
                    "u": user_id,
                    "f": filename,
                    "k": kind,
                    "s": u.size,
                    "c": content,
                    "h": u.sha256,
                },
            )
        return u

    async def get_uploads(self, user_id: uuid.UUID, ids: Sequence[str]) -> list[Upload]:
        if not ids:
            return []
        async with self._engine.connect() as c:
            rows = (
                await c.execute(
                    text(
                        "SELECT id, user_id, filename, kind, size, content, sha256 FROM uploads "
                        "WHERE user_id = :u AND id = ANY(:ids) ORDER BY created_at"
                    ),
                    {"u": user_id, "ids": [uuid.UUID(i) for i in ids]},
                )
            ).all()
        return [
            Upload(r.id, r.user_id, r.filename, r.kind, r.size, bytes(r.content), r.sha256)
            for r in rows
        ]

    # ---- aims --------------------------------------------------------------------------
    _AIM = (
        "SELECT a.id, a.user_id, a.text, a.upload_ids, a.status, a.message, a.aim_type, a.graph_id, a.created_at, "
        "(SELECT count(*) FROM concepts c WHERE c.aim_id = a.id) AS n FROM aims a "
    )

    @staticmethod
    def _aim(r: Any) -> Aim:
        return Aim(
            r.id,
            r.user_id,
            r.text,
            list(r.upload_ids),
            r.status,
            r.message,
            r.aim_type,
            r.graph_id,
            r.created_at,
            r.n,
        )

    async def create_aim(self, user_id: uuid.UUID, text_: str, upload_ids: Sequence[str]) -> Aim:
        aim_id = uuid.uuid4()
        async with self._engine.begin() as c:
            await c.execute(
                text(
                    "INSERT INTO aims (id, user_id, text, upload_ids, status) VALUES (:id, :u, :t, CAST(:up AS jsonb), 'queued')"
                ),
                {"id": aim_id, "u": user_id, "t": text_, "up": _j(list(upload_ids))},
            )
        aim = await self.get_aim(aim_id)
        assert aim is not None
        return aim

    async def delete_aim(self, aim_id: uuid.UUID) -> None:
        async with self._engine.begin() as c:  # documents, chunks and concepts cascade
            await c.execute(text("DELETE FROM aims WHERE id = :id"), {"id": aim_id})

    async def put_seed(
        self,
        seed_id: str,
        keys: Sequence[tuple[str, Sequence[float]]],
        result: dict[str, Any],
        provenance: dict[str, Any],
    ) -> None:
        """Replace a seed's cache rows: one cacheable row per phrasing (ADR-009). Seed rows are
        never referenced by aims (a cache hit copies the graph into a new row)."""
        graph = result["graph"]
        async with self._engine.begin() as c:
            await c.execute(text("DELETE FROM aim_graphs WHERE seed_id = :s"), {"s": seed_id})
            for key, vector in keys:
                await c.execute(
                    text(
                        "INSERT INTO aim_graphs (id, canonical_key, graph, items, aim_type, "
                        "key_embedding, cacheable, seed_id, provenance) VALUES (:id, :k, "
                        "CAST(:g AS jsonb), CAST(:i AS jsonb), CAST(:t AS jsonb), "
                        "CAST(:e AS vector), true, :s, CAST(:p AS jsonb))"
                    ),
                    {
                        "id": uuid.uuid4(),
                        "k": key[:200],
                        "g": _j(graph),
                        "i": _j(result.get("items") or {}),
                        "t": _j(result.get("aim_type")),
                        "e": vec(vector),
                        "s": seed_id,
                        "p": _j(provenance),
                    },
                )

    async def seed_provenance(self, seed_id: str) -> dict[str, Any] | None:
        async with self._engine.connect() as c:
            r = await c.scalar(
                text("SELECT provenance FROM aim_graphs WHERE seed_id = :s LIMIT 1"), {"s": seed_id}
            )
        return dict(r) if r else None

    async def notes_to_hosted(self, user_id: uuid.UUID) -> bool:
        """The learner's opt-in to send upload excerpts to a hosted model (ADR-008)."""
        async with self._engine.connect() as c:
            v = await c.scalar(
                text("SELECT hosted_notes_opt_in FROM users WHERE id = :u"), {"u": user_id}
            )
        return bool(v)

    async def get_aim(self, aim_id: uuid.UUID) -> Aim | None:
        async with self._engine.connect() as c:
            r = (await c.execute(text(self._AIM + "WHERE a.id = :id"), {"id": aim_id})).first()
        return self._aim(r) if r is not None else None

    async def list_aims(self, user_id: uuid.UUID) -> list[Aim]:
        async with self._engine.connect() as c:
            rows = (
                await c.execute(
                    text(self._AIM + "WHERE a.user_id = :u ORDER BY a.created_at DESC LIMIT 100"),
                    {"u": user_id},
                )
            ).all()
        return [self._aim(r) for r in rows]

    async def set_aim_status(
        self,
        aim_id: uuid.UUID,
        status: str,
        message: str | None = None,
        aim_type: dict[str, float] | None = None,
    ) -> None:
        async with self._engine.begin() as c:
            await c.execute(
                text(
                    "UPDATE aims SET status = :s, message = :m, aim_type = COALESCE(CAST(:t AS jsonb), aim_type), "
                    "updated_at = now() WHERE id = :id"
                ),
                {
                    "s": status,
                    "m": message,
                    "t": _j(aim_type) if aim_type is not None else None,
                    "id": aim_id,
                },
            )

    async def fail_stale_compiles(
        self, older_than_s: float, message: str, running: frozenset[uuid.UUID] = frozenset()
    ) -> int:
        """End aims whose job is gone: "compiling" for longer than a job may run (D-093).
        `running`: jobs this worker is still on (the wall clock also counts sleep)."""
        async with self._engine.begin() as c:
            res = await c.execute(
                text(
                    "UPDATE aims SET status = 'failed', message = :m, updated_at = now() "
                    "WHERE status = 'compiling' AND updated_at < now() - make_interval(secs => :s) "
                    "AND NOT (id = ANY(CAST(:r AS uuid[])))"
                ),
                {"m": message, "s": older_than_s, "r": list(running)},
            )
        return res.rowcount

    async def unfinished_aims(self, older_than_s: float) -> list[tuple[Aim, int]]:
        async with self._engine.connect() as c:
            rows = (
                await c.execute(
                    text(
                        self._AIM + "WHERE a.status IN ('queued', 'partial') "
                        "AND a.updated_at < now() - make_interval(secs => :s) "
                        "AND COALESCE(a.message, '') NOT LIKE :g ORDER BY a.created_at DESC"
                    ),
                    {"s": older_than_s, "g": f"%{GAVE_UP}"},
                )
            ).all()
            counts = (
                await c.execute(
                    text(
                        "SELECT aim_id, count(*) AS n FROM compile_jobs "
                        "WHERE stage = :st AND aim_id = ANY(CAST(:ids AS uuid[])) GROUP BY aim_id"
                    ),
                    {"st": QUEUED_AGAIN, "ids": [r.id for r in rows]},
                )
            ).all()
        again = {r.aim_id: int(r.n) for r in counts}
        return [(self._aim(r), again.get(r.id, 0)) for r in rows]

    async def save_compiled(
        self, aim_id: uuid.UUID, result: dict[str, Any], key_vector: Sequence[float] | None
    ) -> list[Concept]:
        graph = result["graph"]
        concepts = concepts_from_graph(
            aim_id, graph, result.get("items") or {}, frozenset(result.get("preparing") or ())
        )
        graph_id = uuid.uuid4()
        async with self._engine.begin() as c:
            await c.execute(
                text(
                    "INSERT INTO aim_graphs (id, canonical_key, graph, items, aim_type, key_embedding, cacheable) "
                    "VALUES (:id, :k, CAST(:g AS jsonb), CAST(:i AS jsonb), CAST(:t AS jsonb), CAST(:e AS vector), :cache)"
                ),
                {
                    "id": graph_id,
                    "k": graph["canonical_key"],
                    "g": _j(graph),
                    "i": _j(result.get("items") or {}),
                    "t": _j(result.get("aim_type")),
                    "e": vec(key_vector) if key_vector is not None else None,
                    "cache": key_vector is not None,
                },
            )
            await self._insert_concepts(c, concepts)
            await c.execute(
                text(
                    "UPDATE aims SET status = :st, message = :m, graph_id = :g, "
                    "aim_type = CAST(:t AS jsonb), updated_at = now() WHERE id = :id"
                ),
                {
                    "st": result.get("status") or "ready",  # or "partial" (D-032)
                    "m": result.get("message"),
                    "g": graph_id,
                    "t": _j(result.get("aim_type")),
                    "id": aim_id,
                },
            )
        return concepts

    @staticmethod
    async def _insert_concepts(c: AsyncConnection, concepts: Sequence[Concept]) -> None:
        for k in concepts:
            await c.execute(
                text(
                    "INSERT INTO concepts (id, aim_id, node_id, position, label, summary, oracle, kernel_task, "
                    "relations, prereqs, mcq, preparing) VALUES (:id, :a, :n, :p, :l, :s, :o, CAST(:kt AS jsonb), "
                    "CAST(:r AS jsonb), CAST(:pr AS jsonb), CAST(:mcq AS jsonb), :prep)"
                ),
                {
                    "id": k.id,
                    "a": k.aim_id,
                    "n": k.node_id,
                    "p": k.position,
                    "l": k.label,
                    "s": k.summary,
                    "o": k.oracle,
                    "kt": _j(k.kernel_task),
                    "r": _j(k.relations),
                    "pr": _j(k.prereqs),
                    "mcq": _j(k.mcq),
                    "prep": k.preparing,
                },
            )

    async def aim_graph(self, aim_id: uuid.UUID) -> dict[str, Any] | None:
        async with self._engine.connect() as c:
            g: dict[str, Any] | None = await c.scalar(
                text(
                    "SELECT g.graph FROM aims a JOIN aim_graphs g ON g.id = a.graph_id WHERE a.id = :id"
                ),
                {"id": aim_id},
            )
        return g

    async def mark_preparing(self, concept_id: uuid.UUID) -> None:
        async with self._engine.begin() as c:
            aim_id = await c.scalar(
                text("UPDATE concepts SET preparing = true WHERE id = :id RETURNING aim_id"),
                {"id": concept_id},
            )
            counts = (
                await c.execute(
                    text(
                        "SELECT count(*) FILTER (WHERE preparing) AS n_left, count(*) AS total "
                        "FROM concepts WHERE aim_id = :a"
                    ),
                    {"a": aim_id},
                )
            ).one()
            await c.execute(
                text(
                    "UPDATE aims SET status = 'partial', message = :m, updated_at = now() WHERE id = :id"
                ),
                {"m": preparing_message(int(counts.n_left), int(counts.total)), "id": aim_id},
            )

    async def fill_concepts(
        self,
        aim_id: uuid.UUID,
        entries: dict[str, dict[str, Any]],
        items: dict[str, list[dict[str, Any]]],
    ) -> tuple[int, int]:
        """D-036: save filled concepts, patch the stored graph, and update the aim status."""
        async with self._engine.begin() as c:
            for nid, entry in entries.items():
                f = filled_fields(entry, items.get(nid, []))
                await c.execute(
                    text(
                        "UPDATE concepts SET oracle = :o, kernel_task = CAST(:kt AS jsonb), "
                        "relations = CAST(:r AS jsonb), mcq = CAST(:mcq AS jsonb), preparing = false "
                        "WHERE aim_id = :a AND node_id = :n AND preparing"
                    ),
                    {
                        "o": f["oracle"],
                        "kt": _j(f["kernel_task"]),
                        "r": _j(f["relations"]),
                        "mcq": _j(f["mcq"]),
                        "a": aim_id,
                        "n": nid,
                    },
                )
            row = (
                await c.execute(
                    text(
                        "SELECT g.id, g.graph, g.items FROM aims a JOIN aim_graphs g "
                        "ON g.id = a.graph_id WHERE a.id = :id FOR UPDATE OF g"
                    ),
                    {"id": aim_id},
                )
            ).first()
            if row is not None:
                graph = dict(row.graph)
                graph["concepts"] = [entries.get(x["node_id"], x) for x in graph["concepts"]]
                await c.execute(
                    text(
                        "UPDATE aim_graphs SET graph = CAST(:g AS jsonb), items = CAST(:i AS jsonb) "
                        "WHERE id = :id"
                    ),
                    {"g": _j(graph), "i": _j({**(row.items or {}), **items}), "id": row.id},
                )
            counts = (
                await c.execute(
                    text(
                        "SELECT count(*) FILTER (WHERE preparing) AS n_left, count(*) AS total "
                        "FROM concepts WHERE aim_id = :a"
                    ),
                    {"a": aim_id},
                )
            ).one()
            left, total = int(counts.n_left), int(counts.total)
            await c.execute(
                text(
                    "UPDATE aims SET status = :s, message = :m, updated_at = now() "
                    "WHERE id = :id AND status = 'partial'"
                ),
                {
                    "s": "partial" if left else "ready",
                    "m": preparing_message(left, total),
                    "id": aim_id,
                },
            )
        return left, total

    async def graph_sources(self, aim_id: uuid.UUID) -> list[dict[str, Any]]:
        async with self._engine.connect() as c:
            r = await c.scalar(
                text(
                    "SELECT g.graph -> 'sources' FROM aims a JOIN aim_graphs g ON g.id = a.graph_id WHERE a.id = :id"
                ),
                {"id": aim_id},
            )
        return list(r or [])

    async def record_job(
        self, aim_id: uuid.UUID, status: str, stage: str, error: str | None, notes: list[str]
    ) -> None:
        async with self._engine.begin() as c:
            await c.execute(
                text(
                    "INSERT INTO compile_jobs (id, aim_id, stage, status, error, notes, started_at, finished_at) "
                    "VALUES (:id, :a, :st, :s, :e, CAST(:n AS jsonb), now(), :fin)"
                ),
                {
                    "id": uuid.uuid4(),
                    "a": aim_id,
                    "st": stage,
                    "s": status,
                    "e": (error or None) and error[:500],
                    "n": _j(notes[:50]),
                    "fin": datetime.now(UTC) if status in ("done", "failed") else None,
                },
            )

    # ---- compile cache (FR-AIM-5) -------------------------------------------------------
    async def lookup(self, vector: Sequence[float]) -> dict[str, Any] | None:
        async with self._engine.connect() as c:
            r = (
                await c.execute(
                    text(
                        "SELECT canonical_key, graph, items, aim_type, 1 - (key_embedding <=> CAST(:v AS vector)) AS sim "
                        "FROM aim_graphs WHERE cacheable ORDER BY key_embedding <=> CAST(:v AS vector), id LIMIT 1"
                    ),
                    {"v": vec(vector)},
                )
            ).first()
        if r is None or float(r.sim) < CACHE_MATCH:
            return None
        return {
            "status": "ready",
            "message": None,
            "graph": r.graph,
            "items": r.items,
            "aim_type": r.aim_type,
            "key": r.canonical_key,  # D-037: the exact phrasing this row was compiled for
        }

    async def store(self, key: str, vector: Sequence[float], result: dict[str, Any]) -> None:
        return None  # written by save_compiled together with the aim's concepts

    # ---- concepts and learning ----------------------------------------------------------
    _CONCEPT = "SELECT id, aim_id, node_id, position, label, summary, oracle, kernel_task, relations, prereqs, mcq, preparing FROM concepts "

    @staticmethod
    def _concept(r: Any) -> Concept:
        return Concept(
            r.id,
            r.aim_id,
            r.node_id,
            r.position,
            r.label,
            r.summary,
            r.oracle,
            r.kernel_task,
            r.relations,
            r.prereqs,
            r.mcq,
            r.preparing,
        )

    async def concepts(self, aim_id: uuid.UUID) -> list[Concept]:
        async with self._engine.connect() as c:
            rows = (
                await c.execute(
                    text(self._CONCEPT + "WHERE aim_id = :a ORDER BY position"), {"a": aim_id}
                )
            ).all()
        return [self._concept(r) for r in rows]

    async def get_concept(self, concept_id: uuid.UUID) -> Concept | None:
        async with self._engine.connect() as c:
            r = (
                await c.execute(text(self._CONCEPT + "WHERE id = :id"), {"id": concept_id})
            ).first()
        return self._concept(r) if r is not None else None

    async def states(
        self, user_id: uuid.UUID, concept_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, ConceptState]:
        if not concept_ids:
            return {}
        async with self._engine.connect() as c:
            rows = (
                await c.execute(
                    text(
                        "SELECT concept_id, stage, score, answered, correct FROM concept_state "
                        "WHERE user_id = :u AND concept_id = ANY(:ids)"
                    ),
                    {"u": user_id, "ids": list(concept_ids)},
                )
            ).all()
        return {
            r.concept_id: ConceptState(r.stage, float(r.score), r.answered, r.correct) for r in rows
        }

    async def put_state(
        self, user_id: uuid.UUID, concept_id: uuid.UUID, state: ConceptState
    ) -> None:
        async with self._engine.begin() as c:
            await c.execute(
                text(
                    "INSERT INTO concept_state (user_id, concept_id, stage, score, answered, correct) "
                    "VALUES (:u, :c, :s, :sc, :a, :k) ON CONFLICT (user_id, concept_id) DO UPDATE SET "
                    "stage = EXCLUDED.stage, score = EXCLUDED.score, answered = EXCLUDED.answered, "
                    "correct = EXCLUDED.correct, updated_at = now()"
                ),
                {
                    "u": user_id,
                    "c": concept_id,
                    "s": state.stage,
                    "sc": state.score,
                    "a": state.answered,
                    "k": state.correct,
                },
            )

    async def move_stage(
        self, user_id: uuid.UUID, concept_id: uuid.UUID, before: Sequence[str], to: str
    ) -> bool:
        async with self._engine.begin() as c:
            r = await c.execute(
                text(
                    "INSERT INTO concept_state (user_id, concept_id, stage) "
                    "SELECT CAST(:u AS uuid), CAST(:c AS uuid), CAST(:to AS varchar) "
                    "WHERE 'NEW' = ANY(CAST(:before AS varchar[])) OR EXISTS (SELECT 1 FROM "
                    "concept_state WHERE user_id = CAST(:u AS uuid) AND concept_id = CAST(:c AS uuid)) "
                    "ON CONFLICT (user_id, concept_id) DO UPDATE SET stage = EXCLUDED.stage, "
                    "updated_at = now() WHERE concept_state.stage = ANY(CAST(:before AS varchar[])) "
                    "RETURNING stage"
                ),
                {"u": user_id, "c": concept_id, "to": to, "before": list(before)},
            )
            return r.first() is not None

    _LESSON = "SELECT id, user_id, concept_id, number, kind, payload, results FROM lessons "

    @staticmethod
    def _lesson(r: Any) -> Lesson:
        return Lesson(r.id, r.user_id, r.concept_id, r.number, r.kind, r.payload, r.results)

    async def add_lesson(self, lesson: Lesson) -> bool:
        async with self._engine.begin() as c:
            r = await c.execute(
                text(
                    "INSERT INTO lessons (id, user_id, concept_id, number, kind, payload) VALUES "
                    "(:id, :u, :c, :n, :k, CAST(:p AS jsonb)) "
                    "ON CONFLICT (user_id, concept_id, number) DO NOTHING RETURNING id"
                ),
                {
                    "id": lesson.id,
                    "u": lesson.user_id,
                    "c": lesson.concept_id,
                    "n": lesson.number,
                    "k": lesson.kind,
                    "p": _j(lesson.payload),
                },
            )
            return r.first() is not None

    async def lessons(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> list[Lesson]:
        async with self._engine.connect() as c:
            rows = await c.execute(
                text(self._LESSON + "WHERE user_id = :u AND concept_id = :c ORDER BY number"),
                {"u": user_id, "c": concept_id},
            )
            return [self._lesson(r) for r in rows.all()]

    async def get_lesson(self, lesson_id: uuid.UUID) -> Lesson | None:
        async with self._engine.connect() as c:
            r = (await c.execute(text(self._LESSON + "WHERE id = :id"), {"id": lesson_id})).first()
        return self._lesson(r) if r is not None else None

    async def add_result(self, lesson_id: uuid.UUID, had: int, result: dict[str, Any]) -> bool:
        async with self._engine.begin() as c:
            r = await c.execute(
                text(
                    "UPDATE lessons SET results = results || CAST(:r AS jsonb) "
                    "WHERE id = :id AND jsonb_array_length(results) = :had RETURNING id"
                ),
                {"id": lesson_id, "r": _j([result]), "had": had},
            )
            return r.first() is not None

    _ITEM = "SELECT id, user_id, concept_id, kind, seed, surface, payload, answered_at, created_at FROM items "

    @staticmethod
    def _item(r: Any) -> Item:
        return Item(
            r.id,
            r.user_id,
            r.concept_id,
            r.kind,
            r.seed,
            r.surface,
            r.payload,
            r.answered_at,
            r.created_at,
        )

    async def add_item(self, item: Item, had: int | None = None) -> bool:
        """One open question per learner and concept (D-105); False when there already is one.
        Two requests at once take turns: the lock lasts until this transaction ends."""
        async with self._engine.begin() as c:
            await c.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                {"k": f"item:{item.user_id}:{item.concept_id}"},
            )
            r = await c.execute(
                text(
                    "INSERT INTO items (id, user_id, concept_id, kind, seed, surface, payload) "
                    "SELECT CAST(:id AS uuid), CAST(:u AS uuid), CAST(:c AS uuid), CAST(:k AS text), "
                    "CAST(:seed AS bigint), CAST(:s AS int), CAST(:p AS jsonb) WHERE NOT EXISTS ("
                    "SELECT 1 FROM items WHERE user_id = CAST(:u AS uuid) AND concept_id = CAST(:c AS uuid) "
                    "AND answered_at IS NULL) AND (CAST(:had AS bigint) IS NULL OR CAST(:had AS bigint) = "
                    "(SELECT count(*) FROM items WHERE user_id = CAST(:u AS uuid) "
                    "AND concept_id = CAST(:c AS uuid))) RETURNING id"
                ),
                {
                    "id": item.id,
                    "u": item.user_id,
                    "c": item.concept_id,
                    "k": item.kind,
                    "seed": item.seed,
                    "s": item.surface,
                    "p": _j(item.payload),
                    "had": had,
                },
            )
            return r.first() is not None

    async def get_item(self, item_id: uuid.UUID) -> Item | None:
        async with self._engine.connect() as c:
            r = (await c.execute(text(self._ITEM + "WHERE id = :id"), {"id": item_id})).first()
        return self._item(r) if r is not None else None

    async def open_item(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> Item | None:
        async with self._engine.connect() as c:
            r = (
                await c.execute(
                    text(
                        self._ITEM
                        + "WHERE user_id = :u AND concept_id = :c AND answered_at IS NULL ORDER BY created_at DESC LIMIT 1"
                    ),
                    {"u": user_id, "c": concept_id},
                )
            ).first()
        return self._item(r) if r is not None else None

    async def count_items(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> int:
        async with self._engine.connect() as c:
            n = await c.scalar(
                text("SELECT count(*) FROM items WHERE user_id = :u AND concept_id = :c"),
                {"u": user_id, "c": concept_id},
            )
        return int(n or 0)

    async def asked_params(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> list[dict[str, Any]]:
        """The numbers or inputs of the kernel questions this learner already had here."""
        async with self._engine.connect() as c:
            rows = await c.scalars(
                text(
                    "SELECT payload -> 'params' FROM items WHERE user_id = :u AND concept_id = :c "
                    "AND jsonb_typeof(payload -> 'params') = 'object' ORDER BY created_at, id"
                ),
                {"u": user_id, "c": concept_id},
            )
            return [dict(r) for r in rows.all()]

    async def answer_item(self, item_id: uuid.UUID) -> bool:
        """Mark answered once; False if it already was (a double submit)."""
        async with self._engine.begin() as c:
            r = await c.execute(
                text(
                    "UPDATE items SET answered_at = now() WHERE id = :id AND answered_at IS NULL RETURNING id"
                ),
                {"id": item_id},
            )
            return r.first() is not None

    async def add_evidence(
        self,
        user_id: uuid.UUID,
        concept_id: uuid.UUID,
        item_id: uuid.UUID | None,
        type_: str,
        outcome: float,
        weight: float,
        judged: bool,
    ) -> None:
        async with self._engine.begin() as c:
            await c.execute(
                text(
                    "INSERT INTO evidence (id, user_id, concept_id, item_id, type, outcome, weight, judged) "
                    "VALUES (:id, :u, :c, :i, :t, :o, :w, :j)"
                ),
                {
                    "id": uuid.uuid4(),
                    "u": user_id,
                    "c": concept_id,
                    "i": item_id,
                    "t": type_,
                    "o": outcome,
                    "w": weight,
                    "j": judged,
                },
            )

    async def evidence(
        self, user_id: uuid.UUID, concept_id: uuid.UUID, limit: int
    ) -> list[Evidence]:
        async with self._engine.connect() as c:
            rows = (
                await c.execute(
                    text(
                        "SELECT concept_id, outcome, weight, judged, created_at FROM evidence "
                        "WHERE user_id = :u AND concept_id = :c ORDER BY created_at DESC, id LIMIT :n"
                    ),
                    {"u": user_id, "c": concept_id, "n": limit},
                )
            ).all()
        return [
            Evidence(r.concept_id, float(r.outcome), float(r.weight), r.judged, r.created_at)
            for r in reversed(rows)
        ]

    # ---- retrieval -----------------------------------------------------------------------
    async def add_document(
        self, aim_id: uuid.UUID, kind: str, title: str, url: str | None, headings: Sequence[str]
    ) -> uuid.UUID:
        doc_id = uuid.uuid4()
        async with self._engine.begin() as c:
            await c.execute(
                text(
                    "INSERT INTO documents (id, aim_id, kind, title, url, headings) "
                    "VALUES (:id, :a, :k, :t, :u, CAST(:h AS jsonb))"
                ),
                {
                    "id": doc_id,
                    "a": aim_id,
                    "k": kind,
                    "t": title[:300],
                    "u": url,
                    "h": _j(list(headings)),
                },
            )
        return doc_id

    async def add(
        self, scope: uuid.UUID, items: Sequence[StoredChunk], vectors: Sequence[Sequence[float]]
    ) -> None:
        async with self._engine.begin() as c:
            for sc, v in zip(items, vectors, strict=True):
                await c.execute(
                    text(
                        "INSERT INTO chunks (id, aim_id, document_id, heading, text, ordinal, embedding) "
                        "VALUES (:id, :a, :d, :h, :t, :o, CAST(:e AS vector)) ON CONFLICT DO NOTHING"
                    ),
                    {
                        "id": sc.chunk.id,
                        "a": scope,
                        "d": uuid.UUID(sc.source_id),
                        "h": sc.chunk.heading[:300],
                        "t": sc.chunk.text,
                        "o": sc.chunk.ordinal,
                        "e": vec(v),
                    },
                )

    _CHUNK = (
        "SELECT ch.id, ch.heading, ch.text, ch.ordinal, d.id AS doc_id, d.title, d.url FROM chunks ch "
        "JOIN documents d ON d.id = ch.document_id "
    )

    @staticmethod
    def _chunk(r: Any) -> StoredChunk:
        return StoredChunk(Chunk(r.id, r.heading, r.text, r.ordinal), str(r.doc_id), r.title, r.url)

    async def by_vector(
        self, scope: uuid.UUID, vector: Sequence[float], k: int
    ) -> list[StoredChunk]:
        async with self._engine.connect() as c:
            rows = (
                await c.execute(
                    text(
                        self._CHUNK
                        + "WHERE ch.aim_id = :a ORDER BY ch.embedding <=> CAST(:v AS vector), ch.id LIMIT :k"
                    ),
                    {"a": scope, "v": vec(vector), "k": k},
                )
            ).all()
        return [self._chunk(r) for r in rows]

    async def by_text(self, scope: uuid.UUID, query: str, k: int) -> list[StoredChunk]:
        async with self._engine.connect() as c:
            rows = (
                await c.execute(
                    text(
                        self._CHUNK
                        + "WHERE ch.aim_id = :a AND ch.tsv @@ websearch_to_tsquery('english', :q) "
                        "ORDER BY ts_rank(ch.tsv, websearch_to_tsquery('english', :q)) DESC, ch.id LIMIT :k"
                    ),
                    {"a": scope, "q": query[:300], "k": k},
                )
            ).all()
        return [self._chunk(r) for r in rows]
