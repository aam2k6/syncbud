from __future__ import annotations

import copy
import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from ..compiler.cache import InMemoryCompileCache
from ..retrieval.search import InMemoryChunkStore, StoredChunk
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
    now,
    preparing_message,
)


@dataclass
class InMemoryLearningStore:
    uploads: dict[uuid.UUID, Upload] = field(default_factory=dict)
    aims: dict[uuid.UUID, Aim] = field(default_factory=dict)
    compiling_since: dict[uuid.UUID, datetime] = field(default_factory=dict)
    notes_opt_in: set[uuid.UUID] = field(default_factory=set)  # ADR-008, off by default
    seeds: dict[str, dict[str, Any]] = field(default_factory=dict)  # ADR-009 provenance
    concept_rows: dict[uuid.UUID, Concept] = field(default_factory=dict)
    state_rows: dict[tuple[uuid.UUID, uuid.UUID], ConceptState] = field(default_factory=dict)
    items: dict[uuid.UUID, Item] = field(default_factory=dict)
    lesson_rows: dict[uuid.UUID, Lesson] = field(default_factory=dict)
    evidence_rows: list[tuple[uuid.UUID, Evidence]] = field(default_factory=list)
    jobs: list[tuple[uuid.UUID, str, str, str | None]] = field(default_factory=list)
    documents: dict[uuid.UUID, tuple[uuid.UUID, str, str, str | None, list[str]]] = field(
        default_factory=dict
    )
    chunks: InMemoryChunkStore = field(default_factory=InMemoryChunkStore)
    cache: InMemoryCompileCache = field(default_factory=InMemoryCompileCache)
    graphs: dict[uuid.UUID, dict[str, Any]] = field(default_factory=dict)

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
        self.uploads[u.id] = u
        return u

    async def get_uploads(self, user_id: uuid.UUID, ids: Sequence[str]) -> list[Upload]:
        out = []
        for i in ids:
            u = self.uploads.get(uuid.UUID(i))
            if u is not None and u.user_id == user_id:
                out.append(u)
        return out

    async def create_aim(self, user_id: uuid.UUID, text: str, upload_ids: Sequence[str]) -> Aim:
        a = Aim(uuid.uuid4(), user_id, text, list(upload_ids), "queued")
        self.aims[a.id] = a
        return a

    async def notes_to_hosted(self, user_id: uuid.UUID) -> bool:
        return user_id in self.notes_opt_in

    async def delete_aim(self, aim_id: uuid.UUID) -> None:
        self.aims.pop(aim_id, None)
        for cid in [k for k, c in self.concept_rows.items() if c.aim_id == aim_id]:
            del self.concept_rows[cid]

    async def put_seed(
        self,
        seed_id: str,
        keys: Sequence[tuple[str, Sequence[float]]],
        result: dict[str, Any],
        provenance: dict[str, Any],
    ) -> None:
        prefix = f"seed:{seed_id}:"
        self.cache.rows = [r for r in self.cache.rows if not r[0].startswith(prefix)]
        for i, (_, vector) in enumerate(keys):
            self.cache.rows.append((f"{prefix}{i}", list(vector), result))
        self.seeds[seed_id] = provenance

    async def seed_provenance(self, seed_id: str) -> dict[str, Any] | None:
        return self.seeds.get(seed_id)

    async def get_aim(self, aim_id: uuid.UUID) -> Aim | None:
        a = self.aims.get(aim_id)
        if a is not None:
            a.concept_count = sum(1 for c in self.concept_rows.values() if c.aim_id == aim_id)
        return a

    async def list_aims(self, user_id: uuid.UUID) -> list[Aim]:
        mine = [a for a in self.aims.values() if a.user_id == user_id]
        for a in mine:
            a.concept_count = sum(1 for c in self.concept_rows.values() if c.aim_id == a.id)
        return sorted(mine, key=lambda a: a.created_at, reverse=True)

    async def set_aim_status(
        self,
        aim_id: uuid.UUID,
        status: str,
        message: str | None = None,
        aim_type: dict[str, float] | None = None,
    ) -> None:
        a = self.aims[aim_id]
        a.status, a.message = status, message
        self.compiling_since[aim_id] = datetime.now(UTC)
        if aim_type is not None:
            a.aim_type = aim_type

    async def unfinished_aims(self, older_than_s: float) -> list[tuple[Aim, int]]:
        limit = datetime.now(UTC) - timedelta(seconds=older_than_s)
        return [
            (a, sum(1 for j in self.jobs if j[0] == a.id and j[2] == QUEUED_AGAIN))
            for a in sorted(self.aims.values(), key=lambda a: a.created_at, reverse=True)
            if a.status in ("queued", "partial")
            and not (a.message or "").endswith(GAVE_UP)
            and self.compiling_since.get(a.id, a.created_at) < limit
        ]

    async def fail_stale_compiles(
        self, older_than_s: float, message: str, running: frozenset[uuid.UUID] = frozenset()
    ) -> int:
        since = self.compiling_since
        limit = datetime.now(UTC) - timedelta(seconds=older_than_s)
        stale = [
            a
            for a in self.aims.values()
            if a.status == "compiling" and since[a.id] < limit and a.id not in running
        ]
        for a in stale:
            a.status, a.message = "failed", message
        return len(stale)

    async def save_compiled(
        self, aim_id: uuid.UUID, result: dict[str, Any], key_vector: Sequence[float] | None
    ) -> list[Concept]:
        concepts = concepts_from_graph(
            aim_id,
            result["graph"],
            result.get("items") or {},
            frozenset(result.get("preparing") or ()),
        )
        for c in concepts:
            self.concept_rows[c.id] = c
        a = self.aims[aim_id]
        a.status, a.message, a.aim_type, a.graph_id = (
            result.get("status") or "ready",  # or "partial" (D-032)
            result.get("message"),
            result.get("aim_type"),
            uuid.uuid4(),
        )
        self.graphs[aim_id] = result["graph"]
        if key_vector is not None:
            await self.cache.store(result["graph"]["canonical_key"], key_vector, result)
        return concepts

    async def graph_sources(self, aim_id: uuid.UUID) -> list[dict[str, Any]]:
        return list(self.graphs.get(aim_id, {}).get("sources", []))

    async def aim_graph(self, aim_id: uuid.UUID) -> dict[str, Any] | None:
        return self.graphs.get(aim_id)

    async def mark_preparing(self, concept_id: uuid.UUID) -> None:
        c = self.concept_rows[concept_id]
        c.preparing = True
        rows = await self.concepts(c.aim_id)
        a = self.aims[c.aim_id]
        a.status, a.message = (
            "partial",
            preparing_message(sum(x.preparing for x in rows), len(rows)),
        )

    async def fill_concepts(
        self,
        aim_id: uuid.UUID,
        entries: dict[str, dict[str, Any]],
        items: dict[str, list[dict[str, Any]]],
    ) -> tuple[int, int]:
        rows = await self.concepts(aim_id)
        for c in rows:
            if c.preparing and c.node_id in entries:
                for k, v in filled_fields(entries[c.node_id], items.get(c.node_id, [])).items():
                    setattr(c, k, v)
                c.preparing = False
        g = self.graphs.get(aim_id)
        if g is not None:
            g["concepts"] = [entries.get(c["node_id"], c) for c in g["concepts"]]
        left = sum(c.preparing for c in rows)
        a = self.aims[aim_id]
        if a.status == "partial":
            a.status = "partial" if left else "ready"
            a.message = preparing_message(left, len(rows))
        return left, len(rows)

    async def record_job(
        self, aim_id: uuid.UUID, status: str, stage: str, error: str | None, notes: list[str]
    ) -> None:
        self.jobs.append((aim_id, status, stage, error))

    async def lookup(self, vector: Sequence[float]) -> dict[str, Any] | None:
        return await self.cache.lookup(vector)

    async def store(self, key: str, vector: Sequence[float], result: dict[str, Any]) -> None:
        return None  # the worker saves with save_compiled (one write path, as in Postgres)

    async def concepts(self, aim_id: uuid.UUID) -> list[Concept]:
        return sorted(
            (c for c in self.concept_rows.values() if c.aim_id == aim_id), key=lambda c: c.position
        )

    async def get_concept(self, concept_id: uuid.UUID) -> Concept | None:
        return self.concept_rows.get(concept_id)

    async def states(
        self, user_id: uuid.UUID, concept_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, ConceptState]:
        return {
            c: self.state_rows[(user_id, c)] for c in concept_ids if (user_id, c) in self.state_rows
        }

    async def put_state(
        self, user_id: uuid.UUID, concept_id: uuid.UUID, state: ConceptState
    ) -> None:
        self.state_rows[(user_id, concept_id)] = state

    async def move_stage(
        self, user_id: uuid.UUID, concept_id: uuid.UUID, before: Sequence[str], to: str
    ) -> bool:
        state = self.state_rows.get((user_id, concept_id)) or ConceptState()
        if state.stage not in before:
            return False
        self.state_rows[(user_id, concept_id)] = replace(state, stage=to)
        return True

    async def add_lesson(self, lesson: Lesson) -> bool:
        if any(
            x.number == lesson.number for x in await self.lessons(lesson.user_id, lesson.concept_id)
        ):
            return False
        self.lesson_rows[lesson.id] = lesson
        return True

    async def lessons(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> list[Lesson]:
        mine = [
            x
            for x in self.lesson_rows.values()
            if x.user_id == user_id and x.concept_id == concept_id
        ]
        return [copy.deepcopy(x) for x in sorted(mine, key=lambda x: x.number)]

    async def get_lesson(self, lesson_id: uuid.UUID) -> Lesson | None:
        return copy.deepcopy(self.lesson_rows.get(lesson_id))

    async def add_result(self, lesson_id: uuid.UUID, had: int, result: dict[str, Any]) -> bool:
        lesson = self.lesson_rows.get(lesson_id)
        if lesson is None or len(lesson.results) != had:
            return False
        lesson.results.append(result)
        return True

    async def add_item(self, item: Item, had: int | None = None) -> bool:
        if await self.open_item(item.user_id, item.concept_id) is not None:
            return False
        if had is not None and had != await self.count_items(item.user_id, item.concept_id):
            return False
        self.items[item.id] = item
        return True

    async def get_item(self, item_id: uuid.UUID) -> Item | None:
        return self.items.get(item_id)

    async def open_item(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> Item | None:
        open_ = [
            i
            for i in self.items.values()
            if i.user_id == user_id and i.concept_id == concept_id and i.answered_at is None
        ]
        return max(open_, key=lambda i: i.created_at, default=None)

    async def count_items(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> int:
        return sum(
            1 for i in self.items.values() if i.user_id == user_id and i.concept_id == concept_id
        )

    async def asked_params(self, user_id: uuid.UUID, concept_id: uuid.UUID) -> list[dict[str, Any]]:
        return [
            i.payload["params"]
            for i in self.items.values()
            if i.user_id == user_id and i.concept_id == concept_id and i.payload.get("params")
        ]

    async def answer_item(self, item_id: uuid.UUID) -> bool:
        item = self.items.get(item_id)
        if item is None or item.answered_at is not None:
            return False
        item.answered_at = now()
        return True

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
        self.evidence_rows.append((user_id, Evidence(concept_id, outcome, weight, judged, now())))

    async def evidence(
        self, user_id: uuid.UUID, concept_id: uuid.UUID, limit: int
    ) -> list[Evidence]:
        rows = [e for u, e in self.evidence_rows if u == user_id and e.concept_id == concept_id]
        return rows[-limit:]

    async def add_document(
        self, aim_id: uuid.UUID, kind: str, title: str, url: str | None, headings: Sequence[str]
    ) -> uuid.UUID:
        doc_id = uuid.uuid4()
        self.documents[doc_id] = (aim_id, kind, title, url, list(headings))
        return doc_id

    async def add(
        self, scope: uuid.UUID, items: Sequence[StoredChunk], vectors: Sequence[Sequence[float]]
    ) -> None:
        await self.chunks.add(scope, items, vectors)

    async def by_vector(
        self, scope: uuid.UUID, vector: Sequence[float], k: int
    ) -> list[StoredChunk]:
        return await self.chunks.by_vector(scope, vector, k)

    async def by_text(self, scope: uuid.UUID, query: str, k: int) -> list[StoredChunk]:
        return await self.chunks.by_text(scope, query, k)

    async def ping(self) -> bool:
        return True
