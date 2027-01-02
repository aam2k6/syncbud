"""PostgresLearningStore against the migrated database (migration 0002). Run by
`make test-integration`; skipped without SYNCBUD_INTEGRATION_DATABASE_URL."""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest
from sqlalchemy import text
from syncbud_api.db import PostgresUserRepository
from syncbud_core.compiler.pipeline import Deps, canonical_key, compile_aim
from syncbud_core.learning import Loop
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.retrieval.chunking import chunk_document
from syncbud_core.retrieval.documents import Document, Section
from syncbud_core.retrieval.embed import HashEmbedder
from syncbud_core.retrieval.search import StoredChunk, hybrid_search
from syncbud_core.store import (
    ConceptState,
    InMemoryLearningStore,
    Item,
    Lesson,
    PostgresLearningStore,
)
from syncbud_core.store.models import QUEUED_AGAIN, gave_up_message
from syncbud_core.testing import FakeKernels, FakeLLM, ground, start_questions

URL = os.environ.get("SYNCBUD_INTEGRATION_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="SYNCBUD_INTEGRATION_DATABASE_URL not set")


async def test_compiled_aim_roundtrip_cache_and_learning_rows() -> None:
    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresLearningStore.from_url(URL)
    try:
        user = await users.create_guest()
        aim = await store.create_aim(user.id, "Understand Bayes' theorem", [])
        router = Router(RouterConfig(local=Provider("local", "m", hosted=False)), FakeLLM())
        # No cache lookup here (the database outlives test runs); the cache is checked below.
        res = await compile_aim(Deps(router, HashEmbedder(), ground, FakeKernels(), None), aim.text)
        assert res.graph is not None and res.key_vector is not None
        concepts = await store.save_compiled(
            aim.id,
            {"graph": res.graph, "items": res.items, "aim_type": res.aim_type},
            res.key_vector,
        )
        got = await store.get_aim(aim.id)
        assert got is not None and got.status == "ready" and got.concept_count == len(concepts) == 6
        assert (await store.graph_sources(aim.id))[0]["kind"] == "wikipedia"
        loaded = await store.concepts(aim.id)
        assert [c.node_id for c in loaded] == [f"c{i}" for i in range(6)] and loaded[1].mcq
        # FR-AIM-5: cosine >= 0.92 hits the cache, an unrelated aim does not
        # the compiler embeds the canonical key, so the lookup must too (as compile_aim does)
        (same,) = await HashEmbedder().embed([canonical_key("understand bayes' theorem")])
        (other,) = await HashEmbedder().embed(["photosynthesis in green plants"])
        assert (await store.lookup(same)) is not None and await store.lookup(other) is None
        # items, single answer, evidence, state
        c = loaded[4]
        item = Item(uuid.uuid4(), user.id, c.id, "math", 1, 0, {"params": {"a": 1}})
        rubric = Item(uuid.uuid4(), user.id, c.id, "rubric", 1, 0, {"mcq": None})
        assert await store.add_item(rubric)
        assert not await store.add_item(item)  # D-105: one open question at a time
        await store.answer_item(rubric.id)
        assert not await store.add_item(item, had=0)  # made from an old count
        assert await store.add_item(item, had=1)
        saved = await store.get_item(item.id)
        assert saved is not None and (saved.kind, saved.seed, saved.surface) == ("math", 1, 0)
        same_time = [
            Item(uuid.uuid4(), user.id, loaded[5].id, "math", k, 0, {"params": {"a": k}})
            for k in range(8)
        ]
        assert sorted(await asyncio.gather(*map(store.add_item, same_time))) == [False] * 7 + [True]
        assert await store.asked_params(user.id, c.id) == [{"a": 1}]  # D-102
        assert await store.asked_params(uuid.uuid4(), c.id) == []
        assert (await store.open_item(user.id, c.id)) is not None
        assert await store.answer_item(item.id) and not await store.answer_item(item.id)
        await store.add_evidence(user.id, c.id, item.id, "transfer", 1.0, 3.0, False)
        assert [e.weight for e in await store.evidence(user.id, c.id, 6)] == [3.0]
        await store.put_state(user.id, c.id, ConceptState("UNDERSTOOD", 0.9, 4, 4))
        await store.put_state(user.id, c.id, ConceptState("UNDERSTOOD", 1.0, 5, 5))
        assert (await store.states(user.id, [c.id]))[c.id].answered == 5
        await store.record_job(aim.id, "done", "ready", None, ["note"])
        assert [a.id for a in await store.list_aims(user.id)] == [aim.id]
    finally:
        await store.dispose()
        await users.dispose()


async def test_FR_AIM_1_hybrid_search_with_pgvector_and_fts() -> None:
    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresLearningStore.from_url(URL)
    try:
        user = await users.create_guest()
        aim = await store.create_aim(user.id, "Bayes", [])
        up = await store.create_upload(user.id, "notes.md", "md", b"# Priors\nA prior.\n")
        assert [u.id for u in await store.get_uploads(user.id, [str(up.id)])] == [up.id]
        assert await store.get_uploads(uuid.uuid4(), [str(up.id)]) == []
        doc = Document(
            "Bayes",
            "wikipedia",
            [
                Section("Intro", "Bayes theorem relates a prior and a likelihood to a posterior."),
                Section("History", "Thomas Bayes was an English minister."),
                Section("Cooking", "Pasta is boiled in salted water."),
            ],
            url="https://en.wikipedia.org/wiki/Bayes",
        )
        doc_id = await store.add_document(aim.id, "wikipedia", doc.title, doc.url, ["Intro"])
        chunks = chunk_document(doc)
        emb = HashEmbedder()
        vecs = await emb.embed([c.text for c in chunks])
        items = [StoredChunk(c, str(doc_id), doc.title, doc.url) for c in chunks]
        await store.add(aim.id, items, vecs)
        await store.add(aim.id, items, vecs)  # idempotent
        hits = await hybrid_search(
            store, emb, None, aim.id, "posterior from prior and likelihood", k=2
        )
        assert hits[0].heading == "Intro" and hits[0].source_url == doc.url
        assert (
            await store.by_text(aim.id, "pasta", 5)
            and await store.by_text(uuid.uuid4(), "pasta", 5) == []
        )
        # same results as the in-memory store's ranking for the top hit
        mem = InMemoryLearningStore()
        await mem.add(aim.id, items, vecs)
        assert (
            await hybrid_search(mem, emb, None, aim.id, "posterior from prior and likelihood", k=1)
        )[0].heading == "Intro"
    finally:
        await store.dispose()
        await users.dispose()


async def test_ADR_008_notes_opt_in_column_and_worker_read() -> None:
    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresLearningStore.from_url(URL)
    try:
        user = await users.create_guest()
        assert user.hosted_notes_opt_in is False
        assert await store.notes_to_hosted(user.id) is False
        await users.set_hosted_notes(user.id, True)
        got = await users.get(user.id)
        assert got is not None and got.hosted_notes_opt_in is True
        assert await store.notes_to_hosted(user.id) is True
        assert await store.notes_to_hosted(uuid.uuid4()) is False
    finally:
        await users.dispose()
        await store.dispose()


async def test_ADR_009_seed_rows_provenance_and_system_user() -> None:
    from syncbud_core.compiler.seeds import SYSTEM_USER_ID

    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresLearningStore.from_url(URL)
    try:
        system = uuid.UUID(SYSTEM_USER_ID)
        assert await users.get(system) is None  # exists (migration 0004) but never signs in
        aim = await store.create_aim(system, "Seed temp", [])
        router = Router(RouterConfig(local=Provider("local", "m", hosted=False)), FakeLLM())
        res = await compile_aim(Deps(router, HashEmbedder(), ground, FakeKernels(), None), "Heaps")
        assert res.graph is not None
        sid = f"it-{uuid.uuid4().hex[:8]}"
        phr = [f"heaps {sid}", f"priority queues {sid}"]
        vecs = await HashEmbedder().embed(phr)
        result = {"graph": res.graph, "items": res.items, "aim_type": res.aim_type}
        await store.put_seed(sid, list(zip(phr, vecs, strict=True)), result, {"tier": "local"})
        await store.put_seed(sid, list(zip(phr, vecs, strict=True)), result, {"tier": "hosted"})
        assert await store.seed_provenance(sid) == {"tier": "hosted"}  # replaced, not added
        for v in vecs:
            assert await store.lookup(v) is not None
        await store.delete_aim(aim.id)
        assert await store.get_aim(aim.id) is None
        assert await store.seed_provenance("no-such-seed") is None
    finally:
        await users.dispose()
        await store.dispose()


async def test_D_036_partial_map_fill_and_mark_preparing() -> None:
    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresLearningStore.from_url(URL)
    try:
        user = await users.create_guest()
        aim = await store.create_aim(user.id, "Understand Bayes' theorem", [])
        router = Router(RouterConfig(local=Provider("local", "m", hosted=False)), FakeLLM())
        res = await compile_aim(Deps(router, HashEmbedder(), ground, FakeKernels(), None), aim.text)
        assert res.graph is not None
        await store.save_compiled(
            aim.id,
            {
                "graph": res.graph,
                "items": res.items,
                "aim_type": res.aim_type,
                "status": "partial",
                "message": "1 of 6 concepts are still being prepared.",
                "preparing": ["c2"],
            },
            None,
        )
        rows = {c.node_id: c for c in await store.concepts(aim.id)}
        assert [n for n, c in rows.items() if c.preparing] == ["c2"]
        graph = await store.aim_graph(aim.id)
        assert graph is not None and graph["canonical_key"] == res.graph["canonical_key"]
        entry = {
            **graph["concepts"][2],
            "relations": [
                {"id": "c2r1", "subject": "Prior", "relation": "scales", "object": "x", "order": 1}
            ],
            "essential_relation_ids": ["c2r1"],
            "kernel_task": {"kind": "rubric", "rubric": ["Explains the prior"]},
            "oracle_binding": {"kind": "rubric", "kernel_id": None},
        }
        mcq = [{"prompt": "Which?", "choices": ["a", "b"], "correct": 0, "why": "a"}]
        assert await store.fill_concepts(aim.id, {"c2": entry}, {"c2": mcq}) == (0, 6)
        got = await store.get_aim(aim.id)
        assert got is not None and got.status == "ready" and got.message is None
        c2 = next(c for c in await store.concepts(aim.id) if c.node_id == "c2")
        assert not c2.preparing and c2.relations[0]["relation"] == "scales" and c2.mcq == mcq
        g2 = await store.aim_graph(aim.id)
        assert g2 is not None and g2["concepts"][2]["relations"][0]["relation"] == "scales"
        await store.mark_preparing(c2.id)
        got = await store.get_aim(aim.id)
        assert got is not None and got.status == "partial"
        assert got.message == "1 of 6 concepts are still being prepared."
    finally:
        await store.dispose()
        await users.dispose()


async def test_D_093_stale_compiles_end_as_failed() -> None:
    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresLearningStore.from_url(URL)
    try:
        user = await users.create_guest()
        old = await store.create_aim(user.id, "stale", [])
        new = await store.create_aim(user.id, "running", [])
        for a in (old, new):
            await store.set_aim_status(a.id, "compiling")
        async with store._engine.begin() as c:
            await c.execute(
                text("UPDATE aims SET updated_at = now() - interval '46 minutes' WHERE id = :id"),
                {"id": old.id},
            )
        await store.fail_stale_compiles(2700, "Please try again.", frozenset({old.id}))
        kept = await store.get_aim(old.id)  # its job is still running
        assert kept is not None and kept.status == "compiling"
        assert await store.fail_stale_compiles(2700, "Please try again.") >= 1
        got = await store.get_aim(old.id)
        assert got is not None and (got.status, got.message) == ("failed", "Please try again.")
        still = await store.get_aim(new.id)
        assert still is not None and still.status == "compiling"
        await store.delete_aim(new.id)
    finally:
        await users.dispose()
        await store.dispose()


async def test_D_127_unfinished_maps_are_found_with_their_count() -> None:
    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresLearningStore.from_url(URL)
    try:
        user = await users.create_guest()
        names = ("queued", "fresh", "partial", "gave up", "ready")
        aims = {n: await store.create_aim(user.id, n, []) for n in names}
        await store.set_aim_status(
            aims["partial"].id, "partial", "1 of 6 concepts are still being prepared."
        )
        await store.set_aim_status(aims["gave up"].id, "partial", gave_up_message(1, 6))
        await store.set_aim_status(aims["ready"].id, "ready")
        async with store._engine.begin() as c:
            await c.execute(
                text(
                    "UPDATE aims SET updated_at = now() - interval '10 minutes' "
                    "WHERE user_id = :u AND id <> :f"
                ),
                {"u": user.id, "f": aims["fresh"].id},
            )
        await store.record_job(aims["partial"].id, "queued", QUEUED_AGAIN, None, [])
        found = {a.text: n for a, n in await store.unfinished_aims(300) if a.user_id == user.id}
        assert found == {"queued": 0, "partial": 1}
        for a in aims.values():
            await store.delete_aim(a.id)
    finally:
        await users.dispose()
        await store.dispose()


async def test_D_100_a_quiz_topic_is_learned_with_shuffled_options() -> None:
    """The shuffled order survives the database: reopening shows it, and answers match it."""
    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresLearningStore.from_url(URL)
    try:
        user = await users.create_guest()
        aim = await store.create_aim(user.id, "Understand Bayes' theorem", [])
        router = Router(RouterConfig(local=Provider("local", "m", hosted=False)), FakeLLM())
        res = await compile_aim(Deps(router, HashEmbedder(), ground, FakeKernels(), None), aim.text)
        assert res.graph is not None and res.key_vector is not None
        saved = {"graph": res.graph, "items": res.items, "aim_type": res.aim_type}
        await store.save_compiled(aim.id, saved, res.key_vector)
        concept = next(c for c in await store.concepts(aim.id) if c.oracle == "rubric" and c.mcq)
        right = {q["prompt"]: q["choices"][q["correct"]] for q in concept.mcq}
        loop = Loop(store, FakeKernels())
        view = await start_questions(loop, user.id, concept)
        for _ in range(4):
            card = view["a2ui"][-1]["updateComponents"]["components"][0]
            again = await start_questions(loop, user.id, concept)
            assert again["a2ui"][-1]["updateComponents"]["components"][0] == card
            ids = {o["label"]: o["id"] for o in card["answer"]["options"]}
            out = await loop.act(
                user.id, uuid.UUID(card["item_id"]), "submit_answer", ids[right[card["prompt"]]]
            )
            assert out["verdict"]["correct"] is True
            view = out["concept"]
        assert view["stage"] == "UNDERSTOOD" and view["progress"]["answered"] == 4
    finally:
        await store.dispose()
        await users.dispose()


async def test_D_130_lessons_and_stages() -> None:
    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresLearningStore.from_url(URL)
    try:
        user = await users.create_guest()
        aim = await store.create_aim(user.id, "Understand Bayes' theorem", [])
        router = Router(RouterConfig(local=Provider("local", "m", hosted=False)), FakeLLM())
        res = await compile_aim(Deps(router, HashEmbedder(), ground, FakeKernels(), None), aim.text)
        assert res.graph is not None and res.key_vector is not None
        saved = {"graph": res.graph, "items": res.items, "aim_type": res.aim_type}
        await store.save_compiled(aim.id, saved, res.key_vector)
        concept = (await store.concepts(aim.id))[4]
        # only from the stages that are named; "NEW" also means: not opened yet
        assert not await store.move_stage(user.id, concept.id, ["TEACH"], "TRANSFER")
        assert await store.states(user.id, [concept.id]) == {}
        assert await store.move_stage(user.id, concept.id, ["NEW"], "TEACH")
        assert not await store.move_stage(user.id, concept.id, ["NEW"], "TRANSFER")
        assert await store.move_stage(user.id, concept.id, ["TEACH"], "TRANSFER")
        assert (await store.states(user.id, [concept.id]))[concept.id].stage == "TRANSFER"

        def lesson(number: int) -> Lesson:
            return Lesson(uuid.uuid4(), user.id, concept.id, number, "math", {"steps": ["≤"]})

        one = lesson(1)
        made = await asyncio.gather(store.add_lesson(one), store.add_lesson(lesson(1)))
        assert sorted(made) == [False, True]
        assert await store.add_lesson(lesson(2))
        first, second = await store.lessons(user.id, concept.id)
        assert (first.number, second.number, first.payload) == (1, 2, {"steps": ["≤"]})
        r = {"correct": True, "shown": False, "at": "now"}
        taken = await asyncio.gather(*(store.add_result(first.id, 0, r) for _ in range(5)))
        assert sorted(taken) == [False] * 4 + [True]
        again = await store.get_lesson(first.id)
        assert again is not None and again.results == [r]
    finally:
        await users.dispose()
        await store.dispose()
