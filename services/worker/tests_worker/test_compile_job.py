from __future__ import annotations

import asyncio
import json
import uuid
from datetime import timedelta
from typing import Any

import fakeredis
import httpx
import pytest
from syncbud_core.compiler.pipeline import Deps
from syncbud_core.compiler.seeds import SYSTEM_USER_ID
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.retrieval import wikipedia
from syncbud_core.retrieval.embed import HashEmbedder, OverlapReranker
from syncbud_core.store import InMemoryLearningStore
from syncbud_core.store.models import QUEUED_AGAIN
from syncbud_core.testing import LABELS, FakeKernels, FakeLLM, ground
from syncbud_worker import queues
from syncbud_worker.main import (
    STALE_COMPILE_S,
    WorkerSettings,
    compile_aim_job,
    run_compile,
    run_fill,
    shutdown,
    startup,
    sweep_lost_jobs,
    sweep_stale_compiles,
)
from syncbud_worker.retrieval import RetrievalWorkerSettings, embed_texts, ground_aim


def _deps_for(llm: FakeLLM, store: InMemoryLearningStore) -> Any:
    router = Router(RouterConfig(local=Provider("local", "ollama_chat/test", hosted=False)), llm)

    def deps_for(aim: Any, progress: Any) -> Deps:
        return Deps(router, HashEmbedder(), ground, FakeKernels(), store, progress)

    return deps_for


async def _listen(redis: fakeredis.FakeAsyncRedis, user_id: uuid.UUID) -> Any:
    pubsub = redis.pubsub()
    await pubsub.subscribe(f"syncbud:events:{user_id}")
    await pubsub.get_message(timeout=1)  # subscribe confirmation
    return pubsub


async def _drain(pubsub: Any) -> list[dict[str, Any]]:
    out = []
    while (m := await pubsub.get_message(timeout=0.2)) is not None:
        if m["type"] == "message":
            out.append(json.loads(m["data"]))
    return out


async def test_compile_job_saves_graph_and_streams_progress() -> None:
    redis = fakeredis.FakeAsyncRedis()
    store = InMemoryLearningStore()
    user = uuid.uuid4()
    aim = await store.create_aim(user, "Understand Bayes' theorem", [])
    pubsub = await _listen(redis, user)
    result = await run_compile({"redis": redis}, store, _deps_for(FakeLLM(), store), aim.id)
    assert result is not None and result.status == "ready"
    saved = await store.get_aim(aim.id)
    assert saved is not None and saved.status == "ready" and saved.concept_count == 6
    concepts = await store.concepts(aim.id)
    assert concepts[1].prereqs == ["c0"] and concepts[1].mcq  # rubric questions stored
    evs = await _drain(pubsub)
    stages = [e["value"]["stage"] for e in evs]
    assert evs[0]["type"] == "CUSTOM" and evs[0]["name"] == "syncbud.compile_progress"
    assert stages[0] == "safety" and stages[-1] == "ready"
    assert ("done", "ready") in [(s, st) for _, s, st, _ in store.jobs]
    # FR-AIM-5: a second aim with the same text is served from the cache
    llm = FakeLLM()
    again = await store.create_aim(user, "understand bayes' theorem", [])
    res2 = await run_compile({"redis": redis}, store, _deps_for(llm, store), again.id)
    assert res2 is not None and res2.cached and "GraphSkeleton" not in llm.calls
    assert len(await store.concepts(again.id)) == 6


async def test_refused_and_crashing_compiles_end_in_a_final_status() -> None:
    redis = fakeredis.FakeAsyncRedis()
    store = InMemoryLearningStore()
    user = uuid.uuid4()
    bad = await store.create_aim(user, "harmful", [])
    await run_compile({"redis": redis}, store, _deps_for(FakeLLM(safety="refuse"), store), bad.id)
    assert (await store.get_aim(bad.id)).status == "refused"  # type: ignore[union-attr]

    def broken(aim: Any, progress: Any) -> Deps:
        raise RuntimeError("boom")

    crash = await store.create_aim(user, "Bayes", [])
    await run_compile({"redis": redis}, store, broken, crash.id)
    assert (await store.get_aim(crash.id)).status == "failed"  # type: ignore[union-attr]
    assert await run_compile({"redis": redis}, store, broken, uuid.uuid4()) is None


async def test_D_093_a_timed_out_compile_ends_as_failed_not_compiling() -> None:
    redis = fakeredis.FakeAsyncRedis()
    store = InMemoryLearningStore()
    user = uuid.uuid4()
    aim = await store.create_aim(user, "Bayes", [])
    pubsub = await _listen(redis, user)

    class Hangs(FakeLLM):
        async def complete(self, req: Any) -> Any:
            await asyncio.sleep(60)

    with pytest.raises(TimeoutError):  # as arq runs a job
        await asyncio.wait_for(
            run_compile({"redis": redis}, store, _deps_for(Hangs(), store), aim.id), 0.2
        )
    saved = await store.get_aim(aim.id)
    assert saved is not None and saved.status == "failed"
    assert (await _drain(pubsub))[-1]["value"]["stage"] == "failed"


async def test_D_093_a_job_stopped_while_saving_ends_as_failed() -> None:
    class SaveFails(InMemoryLearningStore):
        async def save_compiled(self, *a: Any, **kw: Any) -> Any:
            raise asyncio.CancelledError

    redis, store = fakeredis.FakeAsyncRedis(), SaveFails()
    aim = await store.create_aim(uuid.uuid4(), "Bayes", [])
    with pytest.raises(asyncio.CancelledError):
        await run_compile({"redis": redis}, store, _deps_for(FakeLLM(), store), aim.id)
    assert store.aims[aim.id].status == "failed"


async def test_D_093_a_job_stopped_after_saving_keeps_its_map() -> None:
    class StoppedAfterSaving(InMemoryLearningStore):
        async def record_job(self, *a: Any, **kw: Any) -> None:
            if "done" in a:  # written right after the map
                raise asyncio.CancelledError
            await super().record_job(*a, **kw)

    redis, store = fakeredis.FakeAsyncRedis(), StoppedAfterSaving()
    aim = await store.create_aim(uuid.uuid4(), "Bayes", [])
    with pytest.raises(asyncio.CancelledError):
        await run_compile({"redis": redis}, store, _deps_for(FakeLLM(), store), aim.id)
    assert store.aims[aim.id].status == "ready"


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[Any, ...]] = []

    async def enqueue_job(self, *args: Any, **_: Any) -> None:
        self.jobs.append(args)


async def test_D_108_a_cached_map_with_a_misfit_is_filled() -> None:
    store, queue, user = InMemoryLearningStore(), FakeQueue(), uuid.uuid4()
    redis = fakeredis.FakeAsyncRedis()
    redis.enqueue_job = queue.enqueue_job  # type: ignore[attr-defined]
    deps_for = _deps_for(FakeLLM(), store)
    first = await store.create_aim(user, "Understand Bayes' theorem", [])
    res = await run_compile({"redis": redis}, store, deps_for, first.id)
    assert res is not None and res.graph is not None and queue.jobs == []
    for *_, hit in store.cache.rows:
        for n in hit["graph"]["nodes"]:
            if n["id"] == "c4":
                n["label"] = "Mantle Convection"
    again = await store.create_aim(user, "understand bayes' theorem", [])
    out = await run_compile({"redis": redis}, store, deps_for, again.id)
    assert out is not None and out.cached and out.status == "partial" and out.preparing == ["c4"]
    assert queue.jobs == [("fill_aim_job", str(again.id), 1)]

    class Down(FakeLLM):
        async def complete(self, req: Any) -> Any:
            raise ConnectionError("model down")

    down = _deps_for(Down(), store)
    for attempt in (1, 2, 3):  # the model never answers: the map must not stay closed
        left = await run_fill({"redis": redis}, store, down, again.id, attempt)
    now = await store.get_aim(again.id)
    assert left == (0, 6) and now is not None and now.status == "ready"
    c4 = next(c for c in await store.concepts(again.id) if c.node_id == "c4")
    assert c4.oracle == "rubric" and not c4.preparing


async def test_D_093_the_sweep_ends_only_stale_compiles() -> None:
    store = InMemoryLearningStore()
    old, new, done = [await store.create_aim(uuid.uuid4(), x, []) for x in ("a", "b", "c")]
    for a in (old, new, done):
        await store.set_aim_status(a.id, "compiling")
        store.compiling_since[a.id] -= timedelta(seconds=0 if a is new else STALE_COMPILE_S + 1)
    done.status = "ready"
    assert await sweep_stale_compiles({"store": store}) == 1
    assert [a.status for a in (old, new, done)] == ["failed", "compiling", "ready"]


async def test_D_093_the_sweep_leaves_a_running_job_alone_after_the_laptop_slept() -> None:
    redis, store = fakeredis.FakeAsyncRedis(), InMemoryLearningStore()
    aim = await store.create_aim(uuid.uuid4(), "Bayes", [])
    shared: dict[str, Any] = {"redis": redis}
    await startup(shared)
    await shutdown(shared)  # its real database client is not used here
    shared["store"] = store
    swept: list[int] = []

    class SleepsMidway(FakeLLM):
        async def complete(self, req: Any) -> Any:
            if not swept:
                store.compiling_since[aim.id] -= timedelta(seconds=STALE_COMPILE_S + 1)
                swept.append(await sweep_stale_compiles({**shared}))  # as ARQ does
            return await super().complete(req)

    result = await run_compile({**shared}, store, _deps_for(SleepsMidway(), store), aim.id)
    assert swept == [0] and result is not None and result.status == "ready"
    assert shared["compiling"] == set()  # a job that ended is swept again like any other


async def test_compile_job_entry_uses_context() -> None:
    redis = fakeredis.FakeAsyncRedis()
    store = InMemoryLearningStore()
    aim = await store.create_aim(uuid.uuid4(), "harmful", [])
    router = Router(
        RouterConfig(local=Provider("local", "m", hosted=False)), FakeLLM(safety="refuse")
    )
    status = await compile_aim_job(
        {"redis": redis, "store": store, "router": router, "kernels": FakeKernels()}, str(aim.id)
    )
    assert status == "refused"


SEARCH = {"query": {"search": [{"title": "Bayes' theorem"}]}}
EXTRACT = {
    "query": {
        "pages": [
            {
                "title": "Bayes' theorem",
                "extract": "Bayes theorem updates a prior.\n\n== Statement ==\nPosterior is prior times likelihood.\n",
            }
        ]
    }
}


async def test_FR_AIM_1_ground_job_indexes_uploads_and_wikipedia() -> None:
    store = InMemoryLearningStore()
    user = uuid.uuid4()
    up = await store.create_upload(
        user, "notes.md", "md", b"# Priors\nA prior is a belief before data.\n"
    )
    aim = await store.create_aim(user, "Bayes prior", [str(up.id)])

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json=SEARCH if req.url.params.get("list") == "search" else EXTRACT
        )

    ctx = {
        "store": store,
        "embedder": HashEmbedder(),
        "reranker": OverlapReranker(),
        "http": wikipedia.client(httpx.MockTransport(handler)),
    }
    wire = await ground_aim(ctx, str(aim.id), str(user), aim.text, [str(up.id)])
    assert wire["headings"] == ["Priors"]
    kinds = sorted(s["kind"] for s in wire["sources"].values())
    assert kinds == ["upload", "wikipedia"] and wire["passages"]
    # another user's upload id is ignored
    other = await ground_aim(ctx, str(aim.id), str(uuid.uuid4()), aim.text, [str(up.id)])
    assert other["headings"] == []
    assert len((await embed_texts(ctx, ["a", "b"]))[0]) == 384


class FakeJob:
    def __init__(self, value: Any) -> None:
        self.value = value

    async def result(self, timeout: float, poll_delay: float) -> Any:  # noqa: ASYNC109 - mirrors arq.Job
        return self.value


class FakeArq:
    def __init__(self, value: Any) -> None:
        self.value = value
        self.calls: list[tuple[str, str]] = []

    async def enqueue_job(self, name: str, *args: Any, _queue_name: str) -> FakeJob:
        self.calls.append((name, _queue_name))
        return FakeJob(self.value)


async def test_D_010_compile_role_reaches_models_through_the_retrieval_queue() -> None:
    arq = FakeArq([[0.1, 0.2]])
    assert await queues.QueueEmbedder(arq).embed(["x"]) == [[0.1, 0.2]]
    wire = {
        "passages": [],
        "headings": ["H"],
        "sources": {"d": {"kind": "upload", "title": "T", "url": None}},
    }
    g = await queues.QueueGrounder(FakeArq(wire), uuid.uuid4(), uuid.uuid4())("aim", [])
    assert g.headings == ["H"] and g.sources["d"].kind == "upload"
    assert arq.calls == [("embed_texts", queues.RETRIEVAL_QUEUE)]
    assert RetrievalWorkerSettings.queue_name == queues.RETRIEVAL_QUEUE
    assert compile_aim_job in WorkerSettings.functions and WorkerSettings.max_jobs <= 2


async def test_ADR_008_run_compile_reads_the_learner_opt_in() -> None:
    store = InMemoryLearningStore()
    redis = fakeredis.FakeAsyncRedis()
    built: list[Deps] = []
    base = _deps_for(FakeLLM(), store)

    def deps_for(aim: Any, progress: Any) -> Deps:
        built.append(base(aim, progress))
        return built[-1]

    user = uuid.uuid4()
    first = await store.create_aim(user, "Bayes", [])
    await run_compile({"redis": redis}, store, deps_for, first.id)
    store.notes_opt_in.add(user)
    second = await store.create_aim(user, "Bayes again", [])
    await run_compile({"redis": redis}, store, deps_for, second.id)
    assert [d.notes_to_hosted for d in built] == [False, True]


class _NoDetailsFor(FakeLLM):
    failing: tuple[str, ...] = (LABELS[2], LABELS[3])

    async def complete(self, req: Any) -> Any:
        text = req.messages[1]["content"] if len(req.messages) > 1 else ""
        if req.schema_name == "ConceptDetails" and any(x in text for x in self.failing):
            raise TimeoutError
        return await super().complete(req)


class _StillNoDetails(_NoDetailsFor):
    failing = (LABELS[2],)  # by the time of the fill, the other concept's calls work again


async def test_D_032_a_map_with_missing_details_is_saved_as_partial() -> None:
    redis = fakeredis.FakeAsyncRedis()
    store = InMemoryLearningStore()
    user = uuid.uuid4()
    aim = await store.create_aim(user, "Understand Bayes' theorem", [])
    pubsub = await _listen(redis, user)
    result = await run_compile({"redis": redis}, store, _deps_for(_NoDetailsFor(), store), aim.id)
    assert result is not None and result.status == "partial"
    saved = await store.get_aim(aim.id)
    assert saved is not None and saved.status == "partial" and saved.concept_count == 6
    assert saved.message == "2 of 6 concepts are still being prepared."
    assert [e["value"]["stage"] for e in await _drain(pubsub)][-1] == "partial"
    assert ("done", "partial") in [(s, st) for _, s, st, _ in store.jobs]
    assert store.cache.rows == []  # never served to another learner from the cache


class _ArqLikeRedis(fakeredis.FakeAsyncRedis):
    """fakeredis plus arq's enqueue_job, recording the deferred fill jobs."""

    def __init__(self, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        self.enqueued: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    async def enqueue_job(self, name: str, *args: Any, **kw: Any) -> None:
        self.enqueued.append((name, args, kw))


async def _partial_aim(redis: Any, store: InMemoryLearningStore) -> Any:
    aim = await store.create_aim(uuid.uuid4(), "Understand Bayes' theorem", [])
    await run_compile({"redis": redis}, store, _deps_for(_NoDetailsFor(), store), aim.id)
    return aim


async def test_D_036_a_partial_map_is_filled_in_the_background() -> None:
    redis, store = _ArqLikeRedis(), InMemoryLearningStore()
    aim = await _partial_aim(redis, store)
    concepts = await store.concepts(aim.id)
    assert [c.node_id for c in concepts if c.preparing] == ["c2", "c3"]
    assert redis.enqueued == [
        ("fill_aim_job", (str(aim.id), 1), {"_job_id": f"fill:{aim.id}:1", "_defer_by": 0})
    ]
    pubsub = await _listen(redis, aim.user_id)
    out = await run_fill({"redis": redis}, store, _deps_for(FakeLLM(), store), aim.id, 1)
    assert out == (0, 6)
    saved = await store.get_aim(aim.id)
    assert saved is not None and saved.status == "ready" and saved.message is None
    after = {c.node_id: c for c in await store.concepts(aim.id)}
    assert not any(c.preparing for c in after.values())
    c2 = after["c2"]
    assert not (len(c2.relations) == 1 and c2.relations[0]["relation"] == "means")
    graph = await store.aim_graph(aim.id)
    assert graph is not None and graph["concepts"][2]["relations"][0]["relation"] != "means"
    assert [e["value"]["stage"] for e in await _drain(pubsub)] == ["ready"]
    # a second run (duplicate job) does nothing
    assert await run_fill({"redis": redis}, store, _deps_for(FakeLLM(), store), aim.id, 2) is None


async def test_ADR_008_the_fill_job_passes_on_that_the_map_has_notes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from syncbud_worker import main as worker

    redis, store = _ArqLikeRedis(), InMemoryLearningStore()
    aim = await _partial_aim(redis, store)
    store.aims[aim.id].upload_ids = ["u1"]
    seen: list[Any] = []

    async def spy(*args: Any, **kw: Any) -> Any:
        seen.append((args[0].notes_to_hosted, kw["upload_ids"]))

    monkeypatch.setattr(worker, "fill_concepts", spy)
    await run_fill({"redis": redis}, store, _deps_for(FakeLLM(), store), aim.id, 1)
    assert seen == [(False, ["u1"])]


async def test_D_093_a_job_stopped_after_saving_a_partial_map_still_queues_its_fill() -> None:
    class StoppedWhileQueueing(_ArqLikeRedis):
        async def enqueue_job(self, name: str, *args: Any, **kw: Any) -> None:
            if not self.enqueued:
                self.enqueued.append(("stopped", (), {}))
                raise asyncio.CancelledError
            await super().enqueue_job(name, *args, **kw)

    redis, store = StoppedWhileQueueing(), InMemoryLearningStore()
    aim = await store.create_aim(uuid.uuid4(), "Understand Bayes' theorem", [])
    with pytest.raises(asyncio.CancelledError):
        await run_compile({"redis": redis}, store, _deps_for(_NoDetailsFor(), store), aim.id)
    assert store.aims[aim.id].status == "partial"
    assert [(n, a) for n, a, _ in redis.enqueued[1:]] == [("fill_aim_job", (str(aim.id), 1))]


async def test_D_036_fill_retries_then_gives_up_loudly() -> None:
    redis, store = _ArqLikeRedis(), InMemoryLearningStore()
    aim = await _partial_aim(redis, store)
    redis.enqueued.clear()
    still_down = _deps_for(_StillNoDetails(), store)
    assert await run_fill({"redis": redis}, store, still_down, aim.id, 1) == (1, 6)  # c3 filled
    assert [(a, kw["_defer_by"]) for _, a, kw in redis.enqueued] == [((str(aim.id), 2), 120)]
    saved = await store.get_aim(aim.id)
    assert saved is not None and saved.message == "1 of 6 concepts are still being prepared."
    redis.enqueued.clear()
    assert await run_fill({"redis": redis}, store, still_down, aim.id, 3) == (1, 6)
    assert redis.enqueued == []  # the last attempt never queues another
    saved = await store.get_aim(aim.id)
    assert saved is not None and saved.status == "partial"
    assert saved.message == "1 of 6 concepts could not be prepared yet."


async def test_D_110_a_stopped_fill_queues_the_next_attempt_then_gives_up_loudly() -> None:
    redis, store = _ArqLikeRedis(), InMemoryLearningStore()
    aim = await _partial_aim(redis, store)
    pubsub = await _listen(redis, aim.user_id)
    ctx: dict[str, Any] = {"redis": redis}

    class Hangs(FakeLLM):
        async def complete(self, req: Any) -> Any:
            await asyncio.sleep(60)

    async def stopped(attempt: int) -> None:
        with pytest.raises(TimeoutError):  # how arq ends a job that ran out of time
            await asyncio.wait_for(
                run_fill(ctx, store, _deps_for(Hangs(), store), aim.id, attempt), 0.2
            )

    await stopped(1)
    await stopped(2)
    assert [a for _, a, _ in redis.enqueued] == [(str(aim.id), n) for n in (1, 2, 3)]
    await stopped(3)
    assert len(redis.enqueued) == 3  # no attempt after the last
    now = await store.get_aim(aim.id)
    assert now is not None and now.status == "partial"
    assert now.message == "2 of 6 concepts could not be prepared yet."
    assert (await _drain(pubsub))[-1]["value"]["stage"] == "partial"


async def test_D_110_a_fill_stopped_after_saving_everything_is_not_repeated() -> None:
    redis, store = _ArqLikeRedis(), InMemoryLearningStore()
    aim = await _partial_aim(redis, store)
    save = store.fill_concepts

    async def saves_then_stops(*a: Any) -> Any:
        await save(*a)
        raise asyncio.CancelledError

    store.fill_concepts = saves_then_stops  # type: ignore[assignment]
    with pytest.raises(asyncio.CancelledError):
        await run_fill({"redis": redis}, store, _deps_for(FakeLLM(), store), aim.id, 1)
    now = await store.get_aim(aim.id)
    assert now is not None and now.status == "ready" and len(redis.enqueued) == 1


async def test_D_110_a_failed_save_queues_the_next_attempt() -> None:
    redis, store = _ArqLikeRedis(), InMemoryLearningStore()
    aim = await _partial_aim(redis, store)

    async def database_gone(*a: Any) -> Any:
        raise ConnectionError

    store.fill_concepts = database_gone  # type: ignore[assignment]
    with pytest.raises(ConnectionError):
        await run_fill({"redis": redis}, store, _deps_for(FakeLLM(), store), aim.id, 1)
    assert redis.enqueued[-1][1] == (str(aim.id), 2)
    assert redis.enqueued[-1][2] == {"_job_id": f"fill:{aim.id}:2", "_defer_by": 120}


async def test_D_110_a_stopped_last_attempt_still_opens_maths_misfits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis, store = _ArqLikeRedis(), InMemoryLearningStore()
    aim = await _partial_aim(redis, store)
    graph = await store.aim_graph(aim.id)
    assert graph is not None
    todo = {c.node_id for c in await store.concepts(aim.id) if c.preparing}
    for c in graph["concepts"]:
        if c["node_id"] in todo:
            c["kernel_task"] = {"kind": "math", "family": "no.such_family"}

    async def stops(*a: Any, **kw: Any) -> Any:
        raise asyncio.CancelledError

    monkeypatch.setattr("syncbud_worker.main.fill_concepts", stops)
    with pytest.raises(asyncio.CancelledError):
        await run_fill({"redis": redis}, store, _deps_for(FakeLLM(), store), aim.id, 3)
    now = await store.get_aim(aim.id)
    assert now is not None and now.status == "ready" and len(redis.enqueued) == 1


async def test_D_110_a_stop_while_waiting_for_the_kernels_uses_up_no_attempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis, store = _ArqLikeRedis(), InMemoryLearningStore()
    aim = await _partial_aim(redis, store)

    async def stops(*a: Any) -> Any:
        raise asyncio.CancelledError

    monkeypatch.setattr("syncbud_worker.main.kernels_down", stops)
    with pytest.raises(asyncio.CancelledError):
        await run_fill(
            {"redis": redis}, store, _deps_for(FakeLLM(), store), aim.id, 3, 5, waiting=True
        )
    assert redis.enqueued[-1][1] == (str(aim.id), 3, 6, True)


@pytest.mark.parametrize("attempt", [1, 3])
@pytest.mark.parametrize("stopped_in", ["kernels_down", "events.publish"])
async def test_D_110_a_stop_around_a_kernel_wait_leaves_only_the_wait(
    monkeypatch: pytest.MonkeyPatch, stopped_in: str, attempt: int
) -> None:
    from syncbud_core.compiler.kernels import KernelUnavailableError

    class Down(FakeKernels):
        async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
            raise KernelUnavailableError("ConnectError")

    redis, store = _ArqLikeRedis(), InMemoryLearningStore()

    def with_down(llm: FakeLLM) -> Any:
        def deps(a: Any, progress: Any) -> Any:
            d = _deps_for(llm, store)(a, progress)
            d.kernels = Down()
            return d

        return deps

    aim = await store.create_aim(uuid.uuid4(), "Understand Bayes' theorem", [])
    await run_compile({"redis": redis}, store, with_down(_NoDetailsFor()), aim.id)
    redis.enqueued.clear()

    async def stops(*a: Any) -> Any:
        raise asyncio.CancelledError

    monkeypatch.setattr(f"syncbud_worker.main.{stopped_in}", stops)
    with pytest.raises(asyncio.CancelledError):
        await run_fill({"redis": redis}, store, with_down(FakeLLM()), aim.id, attempt)
    ((_, args, kw),) = redis.enqueued  # the wait, and no second chain or lost attempt
    assert args == (str(aim.id), attempt, 1, True)
    assert kw["_job_id"] == f"fill:{aim.id}:{attempt}:w1"
    now = await store.get_aim(aim.id)
    assert now is not None and now.message is not None and "could not" not in now.message


async def test_D_036_fill_job_is_registered_with_a_timeout() -> None:
    names = {getattr(f, "name", getattr(f, "__name__", "")) for f in WorkerSettings.functions}
    assert "fill_aim_job" in names


async def test_D_102_a_long_kernel_outage_uses_up_no_fill_attempt() -> None:
    from syncbud_core.compiler.kernels import KernelUnavailableError
    from syncbud_worker.main import KERNEL_WAIT_S

    class Kernels(FakeKernels):
        down = True

        async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
            if self.down:
                raise KernelUnavailableError("ConnectError")
            return await super().run(kernel, op, payload)

    redis, store, kernels = _ArqLikeRedis(), InMemoryLearningStore(), Kernels()
    make = _deps_for(FakeLLM(), store)

    def deps(a: Any, progress: Any) -> Any:
        d = make(a, progress)
        d.kernels = kernels
        return d

    # compiled with two concepts the model lost, and one whose code check could not run
    aim = await store.create_aim(uuid.uuid4(), "Understand Bayes' theorem", [])
    lost = _deps_for(_NoDetailsFor(), store)

    def first_deps(a: Any, progress: Any) -> Any:
        d = lost(a, progress)
        d.kernels = kernels
        return d

    await run_compile({"redis": redis}, store, first_deps, aim.id)

    before = {c.node_id for c in await store.concepts(aim.id) if c.preparing}
    assert {"c2", "c3"} < before
    redis.enqueued.clear()
    first = await run_fill({"redis": redis}, store, deps, aim.id, 1)
    waiting = {c.node_id for c in await store.concepts(aim.id) if c.preparing}
    assert first == (len(waiting), 6) and waiting == before - {"c2", "c3"}
    calls = 0

    def no_model(a: Any, progress: Any) -> Any:
        nonlocal calls
        d = deps(a, progress)

        class Counting(FakeLLM):
            async def complete(self, req: Any) -> Any:
                nonlocal calls
                calls += 1
                return await super().complete(req)

        d.router.transport = Counting()
        return d

    for waits in range(1, 7):  # half an hour
        ((_, args, kw),) = redis.enqueued
        assert args == (str(aim.id), 1, waits, True) and kw["_defer_by"] == KERNEL_WAIT_S
        assert kw["_job_id"].endswith(f":w{waits}")
        redis.enqueued.clear()
        assert await run_fill({"redis": redis}, store, no_model, aim.id, *args[1:]) is None
    assert calls == 0
    kernels.down = False
    assert await run_fill({"redis": redis}, store, deps, aim.id, 1, 7, True) == (0, 6)


async def test_D_102_the_wait_for_the_kernels_ends_after_a_day() -> None:
    from syncbud_core.compiler.kernels import KernelUnavailableError
    from syncbud_worker.main import KERNEL_WAITS

    class Down(FakeKernels):
        async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
            raise KernelUnavailableError("ConnectError")

    redis, store = _ArqLikeRedis(), InMemoryLearningStore()
    make = _deps_for(FakeLLM(), store)

    def deps(a: Any, progress: Any) -> Any:
        d = make(a, progress)
        d.kernels = Down()
        return d

    aim = await store.create_aim(uuid.uuid4(), "Understand Bayes' theorem", [])
    await run_compile({"redis": redis}, store, deps, aim.id)

    jobs, seconds, ids = 0, 0, set()
    while redis.enqueued:
        ((_, args, kw),) = redis.enqueued
        redis.enqueued.clear()
        jobs, seconds = jobs + 1, seconds + kw["_defer_by"]
        ids.add(kw["_job_id"])
        await run_fill({"redis": redis}, store, deps, aim.id, *args[1:])
    assert jobs == len(ids) <= KERNEL_WAITS + 4 and 23 <= seconds / 3600 <= 25
    saved = await store.get_aim(aim.id)
    assert saved is not None and "could not be prepared" in (saved.message or "")


async def test_D_102_what_needs_only_the_model_does_not_wait_for_the_kernels() -> None:
    from syncbud_core.compiler.kernels import KernelUnavailableError
    from syncbud_worker.main import FILL_DELAYS_S

    class Down(FakeKernels):
        async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
            raise KernelUnavailableError("ConnectError")

    redis, store = _ArqLikeRedis(), InMemoryLearningStore()

    def with_model(llm: Any) -> Any:
        make = _deps_for(llm, store)

        def deps(a: Any, progress: Any) -> Any:
            d = make(a, progress)
            d.kernels = Down()
            return d

        return deps

    aim = await store.create_aim(uuid.uuid4(), "Understand Bayes' theorem", [])
    await run_compile({"redis": redis}, store, with_model(_NoDetailsFor()), aim.id)
    # the model fails again in the first fill, then comes back; the kernels stay down
    for attempt, llm in ((1, _NoDetailsFor()), (2, FakeLLM())):
        ((_, args, kw),) = redis.enqueued
        assert args[1] == attempt and kw["_defer_by"] == FILL_DELAYS_S[attempt - 1]
        redis.enqueued.clear()
        await run_fill({"redis": redis}, store, with_model(llm), aim.id, *args[1:])
    left = {c.node_id for c in await store.concepts(aim.id) if c.preparing}
    assert left and not left & {"c2", "c3"}
    ((_, args, _),) = redis.enqueued
    assert args[1:] == (2, 1, True)  # only the kernels are missing now: wait, same attempt


async def test_D_102_one_failing_check_is_not_an_outage() -> None:
    from syncbud_core.compiler.kernels import KernelUnavailableError
    from syncbud_worker.main import FILL_ATTEMPTS

    class OneBad(FakeKernels):
        async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
            if op == "differential":
                raise KernelUnavailableError("ReadTimeout")
            return await super().run(kernel, op, payload)

    redis, store = _ArqLikeRedis(), InMemoryLearningStore()
    make = _deps_for(FakeLLM(), store)

    def deps(a: Any, progress: Any) -> Any:
        d = make(a, progress)
        d.kernels = OneBad()
        return d

    aim = await store.create_aim(uuid.uuid4(), "Understand Bayes' theorem", [])
    await run_compile({"redis": redis}, store, deps, aim.id)
    jobs = 0
    while redis.enqueued and jobs < 20:
        ((_, args, _),) = redis.enqueued
        redis.enqueued.clear()
        jobs += 1
        await run_fill({"redis": redis}, store, deps, aim.id, *args[1:])
    assert jobs == FILL_ATTEMPTS


def test_D_113_the_worker_never_turns_the_recovery_step_on() -> None:
    from types import SimpleNamespace

    from syncbud_worker.main import compile_deps

    ctx = {"redis": None, "kernels": FakeKernels(), "store": InMemoryLearningStore()}
    aim = SimpleNamespace(id=uuid.uuid4(), user_id=uuid.uuid4())
    router = Router(RouterConfig(local=Provider("local", "m", hosted=False)), FakeLLM())
    assert compile_deps(ctx)(router, aim).recover is False


def _older(store: InMemoryLearningStore, aim: Any) -> None:
    store.compiling_since[aim.id] = aim.created_at - timedelta(minutes=10)


class _KeepsJobs(_ArqLikeRedis):
    """Like ARQ: a queued job has its key until it ends."""

    async def enqueue_job(self, name: str, *args: Any, **kw: Any) -> None:
        await super().enqueue_job(name, *args, **kw)
        await self.set(f"arq:job:{kw['_job_id']}", b"x")

    async def reboot(self) -> None:
        await self.flushall()
        self.enqueued.clear()


async def _lost_maps() -> tuple[_KeepsJobs, InMemoryLearningStore, Any, Any, dict[str, Any]]:
    redis, store = _KeepsJobs(), InMemoryLearningStore()
    partial = await _partial_aim(redis, store)
    queued = await store.create_aim(uuid.uuid4(), "Recursion", [])
    await redis.reboot()
    return redis, store, partial, queued, {"redis": redis, "store": store}


async def test_D_127_a_job_lost_in_a_reboot_is_queued_again() -> None:
    redis, store, partial, queued, ctx = await _lost_maps()
    assert await sweep_lost_jobs(ctx) == 0  # just saved: its job may be on the way
    await redis.reboot()
    _older(store, partial)
    _older(store, queued)
    await redis.set(f"arq:result:fill:{partial.id}:1", b"x")  # would make ARQ refuse the job
    assert await sweep_lost_jobs(ctx) == 2
    assert {(n, a, kw["_defer_by"]) for n, a, kw in redis.enqueued} == {
        ("compile_aim_job", (str(queued.id),), 120),
        ("fill_aim_job", (str(partial.id), 1), 120),
    }
    assert not await redis.exists(f"arq:result:fill:{partial.id}:1")
    await redis.delete("syncbud:sweep-lost-jobs")
    assert await sweep_lost_jobs(ctx) == 0  # both have a job now


async def test_D_127_maps_with_a_job_and_seeds_are_left_alone() -> None:
    redis, store, filling, waiting, ctx = await _lost_maps()
    seed = await store.create_aim(uuid.UUID(SYSTEM_USER_ID), "Chess", [])
    for a in (waiting, filling, seed):
        _older(store, a)
    await redis.set(f"arq:job:compile:{waiting.id}", b"x")
    assert await sweep_lost_jobs({**ctx, "filling": {filling.id}}) == 0 and redis.enqueued == []


async def test_D_127_old_maps_do_not_fill_the_queue() -> None:
    redis, store, *_, ctx = await _lost_maps()
    for a in [*store.aims.values()] + [
        await store.create_aim(uuid.uuid4(), f"map {i}", []) for i in range(5)
    ]:
        _older(store, a)
    assert await sweep_lost_jobs(ctx) == 2
    for _ in range(3):  # ARQ makes up for the runs it missed while the laptop slept
        assert await sweep_lost_jobs(ctx) == 0
        await redis.delete("syncbud:sweep-lost-jobs")
    assert len(redis.enqueued) == 2


async def test_D_127_a_map_that_keeps_losing_its_job_ends_loudly() -> None:
    redis, store, partial, queued, ctx = await _lost_maps()
    _older(store, partial)
    _older(store, queued)
    swept = []
    for _ in range(5):
        swept.append(await sweep_lost_jobs(ctx))
        await redis.reboot()
    assert swept == [2, 2, 2, 0, 0]
    a, b = await store.get_aim(partial.id), await store.get_aim(queued.id)
    assert a is not None and a.message == "2 of 6 concepts could not be prepared yet."
    assert b is not None and b.status == "failed"


async def test_D_127_a_partial_map_with_nothing_left_becomes_ready() -> None:
    _, store, partial, _, ctx = await _lost_maps()
    for c in await store.concepts(partial.id):
        c.preparing = False
    _older(store, partial)
    store.jobs += [(partial.id, "queued", QUEUED_AGAIN, None)] * 3
    await sweep_lost_jobs(ctx)
    now = await store.get_aim(partial.id)
    assert now is not None and (now.status, now.message) == ("ready", None)


async def test_D_127_no_sweep_on_recordings(monkeypatch: pytest.MonkeyPatch) -> None:
    redis, store, partial, _, ctx = await _lost_maps()
    _older(store, partial)
    monkeypatch.setenv("SYNCBUD_LLM_CASSETTE", "/cassettes/llm.json")
    assert await sweep_lost_jobs(ctx) == 0 and redis.enqueued == []


async def test_D_127_one_broken_map_does_not_stop_the_others() -> None:
    redis, store, partial, queued, ctx = await _lost_maps()
    _older(store, partial)
    _older(store, queued)
    get = store.get_aim

    async def breaks(aim_id: uuid.UUID) -> Any:
        if aim_id == queued.id:
            raise RuntimeError("boom")
        return await get(aim_id)

    store.get_aim = breaks  # type: ignore[method-assign]
    assert await sweep_lost_jobs(ctx) == 1
    assert [n for n, _, _ in redis.enqueued] == ["fill_aim_job"]


async def test_D_127_a_second_job_never_compiles_a_finished_map_again() -> None:
    redis, store = fakeredis.FakeAsyncRedis(), InMemoryLearningStore()
    aim = await store.create_aim(uuid.uuid4(), "Understand Bayes' theorem", [])
    llm = FakeLLM()
    assert await run_compile({"redis": redis}, store, _deps_for(llm, store), aim.id)
    calls = len(llm.calls)
    assert await run_compile({"redis": redis}, store, _deps_for(llm, store), aim.id) is None
    now = await store.get_aim(aim.id)
    assert now is not None and now.status == "ready" and len(llm.calls) == calls


@pytest.mark.parametrize(
    ("status", "message"),
    [("ready", None), ("partial", "2 of 6 concepts could not be prepared yet.")],
)
async def test_D_127_a_job_that_ends_during_the_sweep_is_not_queued_again(
    status: str, message: str | None
) -> None:
    redis, store, partial, _, ctx = await _lost_maps()
    _older(store, partial)
    listed = store.unfinished_aims

    async def then_ends(older_than_s: float) -> Any:
        rows = await listed(older_than_s)
        await store.set_aim_status(partial.id, status, message)
        return rows

    store.unfinished_aims = then_ends  # type: ignore[method-assign]
    assert await sweep_lost_jobs(ctx) == 0 and redis.enqueued == []


async def test_D_127_one_sweep_at_a_time() -> None:
    redis, store, partial, _, ctx = await _lost_maps()
    _older(store, partial)
    await redis.set("syncbud:sweep-lost-jobs", "1")  # another worker is on it
    assert await sweep_lost_jobs(ctx) == 0 and redis.enqueued == []


async def test_D_127_fills_waiting_for_the_exercise_runner_do_not_block_the_sweep() -> None:
    redis, store, partial, _, ctx = await _lost_maps()
    _older(store, partial)
    for _ in range(2):
        await redis.set(f"arq:job:fill:{uuid.uuid4()}:1:w5", b"x")
    assert await sweep_lost_jobs(ctx) == 1
