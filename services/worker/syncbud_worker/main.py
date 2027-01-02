"""ARQ worker, compile role (SRS 10.2, D-010): compiles aims with the LLM router.

Heavy models live in the retrieval role (retrieval.py); this role reaches them through the
retrieval queue, so it stays small (LiteLLM + LangGraph).
"""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import timedelta
from typing import Any, ClassVar

import httpx
import structlog
from arq import Retry, cron, func
from syncbud_core import events
from syncbud_core.compiler.families import family_fits
from syncbud_core.compiler.kernels import HttpKernelClient, KernelCallError, KernelUnavailableError
from syncbud_core.compiler.pipeline import CompileResult, Deps, compile_aim, fill_concepts
from syncbud_core.compiler.seeds import SYSTEM_USER_ID
from syncbud_core.llm import Router
from syncbud_core.llm.config import from_env
from syncbud_core.llm.factory import transport_from_env
from syncbud_core.llm.usage import RedisUsageStore
from syncbud_core.profile.models import ProfileHobby
from syncbud_core.profile.store import PostgresProfileStore
from syncbud_core.profiler.cache import PostgresHobbyCache
from syncbud_core.profiler.pipeline import ProfilerDeps, archetypes_category, deepen, fill, resolve
from syncbud_core.retrieval.wikipedia import WikipediaAPIError, client
from syncbud_core.store import LearningStore, PostgresLearningStore
from syncbud_core.store.models import GAVE_UP, QUEUED_AGAIN, gave_up_message

from .httpcassette import http_transport
from .prewarm import PREWARM_JOB_TIMEOUT_S, prewarm_hobbies_job
from .queues import QueueEmbedder, QueueGrounder, arq_redis_settings
from .seeds import SEED_JOB_TIMEOUT_S, seed_aims_job

log = structlog.get_logger()

# D-036: concepts a compile left "preparing" are filled in the background. A few attempts with
# growing gaps, then the job gives up loudly (CLAUDE.md rule 6: never retry forever).
FILL_ATTEMPTS = 3
FILL_DELAYS_S = (0, 120, 600)  # before attempt 1, 2, 3
FILL_JOB_TIMEOUT_S = 1800


JOB_TIMEOUT_S = 1800  # CPU-only local model; progress is streamed throughout (NFR-PERF-2)
STALE_COMPILE_S = JOB_TIMEOUT_S + 900  # no job can still be running
STOPPED_MESSAGE = "This map could not be finished. Please try again."


async def ping(ctx: dict[str, Any]) -> str:
    log.info("worker.ping", job_id=ctx.get("job_id"))
    return "pong"


async def run_compile(
    ctx: dict[str, Any], store: LearningStore, deps_for: Any, aim_id: uuid.UUID
) -> CompileResult | None:
    """Shared by the job and tests: status updates, progress events, saving the result."""
    aim = await store.get_aim(aim_id)
    if aim is None:
        log.warning("compile.unknown_aim", aim_id=str(aim_id))
        return None
    if aim.status != "queued":  # a second job for the same map (D-127): never over a finished one
        log.warning("compile.not_queued", aim_id=str(aim_id), status=aim.status)
        return None
    redis = ctx["redis"]
    last = {"stage": "queued"}

    async def progress(stage: str, message: str, n: int) -> None:
        last["stage"] = stage
        await events.publish(redis, aim.user_id, events.compile_progress(aim.id, stage, message, n))

    running: set[uuid.UUID] = ctx.setdefault("compiling", set())  # made in startup
    running.add(aim.id)  # the sweep leaves these alone, however long the laptop slept
    try:
        result = await _compile_and_save(ctx, store, deps_for, aim, progress, last)
    except (asyncio.CancelledError, Exception) as exc:
        # A job timeout, a worker restart, or a failed save. Jobs run once (max_tries), so
        # without this the aim would stay "compiling" for ever (D-093).
        log.error(
            "compile.stopped", aim_id=str(aim.id), stage=last["stage"], error=type(exc).__name__
        )
        await _end_stopped(ctx, store, aim.id, last["stage"], type(exc).__name__, progress)
        raise
    finally:
        running.discard(aim.id)
    n = len(result.graph["concepts"]) if result.graph else 0
    await progress(result.status, result.message or "Your concept map is ready", n)
    return result


async def _end_stopped(
    ctx: dict[str, Any],
    store: LearningStore,
    aim_id: uuid.UUID,
    stage: str,
    error: str,
    progress: Any,
) -> None:
    """Best effort: each step is tried even if another fails; the sweep catches the rest. A map
    that was saved before the job stopped keeps its status, and a partial one is still filled in
    (one job id per attempt, so queueing the fill twice does nothing)."""
    try:
        now = await store.get_aim(aim_id)
        if now is not None and now.status == "partial":
            await enqueue_fill(ctx, aim_id, 1)
        if now is None or now.status not in ("queued", "compiling"):
            return
        await store.set_aim_status(aim_id, "failed", STOPPED_MESSAGE)
        await store.record_job(aim_id, "failed", stage, error, [])
    except Exception:
        log.exception("compile.stop_not_saved", aim_id=str(aim_id))
    try:
        await progress("failed", STOPPED_MESSAGE, 0)
    except Exception:
        log.exception("compile.stop_not_sent", aim_id=str(aim_id))


async def _compile_and_save(
    ctx: dict[str, Any],
    store: LearningStore,
    deps_for: Any,
    aim: Any,
    progress: Any,
    last: dict[str, str],
) -> CompileResult:
    await store.set_aim_status(aim.id, "compiling")
    await store.record_job(aim.id, "running", "queued", None, [])
    try:
        deps = deps_for(aim, progress)
        # ADR-008: read the learner's consent at compile time; off by default.
        deps.notes_to_hosted = await store.notes_to_hosted(aim.user_id)
        result = await compile_aim(deps, aim.text, aim.upload_ids)
    except Exception as exc:
        log.exception("compile.crashed", aim_id=str(aim.id))
        result = CompileResult("failed", "Something went wrong while compiling. Please try again.")
        await store.record_job(aim.id, "failed", last["stage"], type(exc).__name__, [])
    if result.status in ("ready", "partial") and result.graph is not None:
        await store.save_compiled(
            aim.id,
            {
                "graph": result.graph,
                "items": result.items,
                "aim_type": result.aim_type,
                "status": result.status,
                "message": result.message,
                "preparing": result.preparing,
            },
            None if result.cached or result.preparing else result.key_vector,
        )
        if result.status == "partial":  # at once: nothing after this may lose the fill
            await enqueue_fill(ctx, aim.id, 1)
        await store.record_job(aim.id, "done", result.status, None, result.notes)
    else:
        await store.set_aim_status(aim.id, result.status, result.message, result.aim_type)
        await store.record_job(
            aim.id,
            "failed" if result.status == "failed" else "done",
            result.status,
            None,
            result.notes,
        )
    return result


KERNEL_WAIT_S = 300
KERNEL_WAITS = 288  # per map, over all its attempts: a day of 5-minute checks, then it gives up


async def enqueue_fill(
    ctx: dict[str, Any],
    aim_id: uuid.UUID,
    attempt: int,
    waits: int = 0,
    waiting: bool = False,
    delay_s: int = 0,
) -> bool:
    """`waiting`: the kernel runner is all that is missing, so only look whether it is back.
    `waits`: how often that was done for this map, over all attempts."""
    enqueue = getattr(ctx["redis"], "enqueue_job", None)
    if enqueue is None:  # only in tests that pass a plain Redis client
        log.warning("compile.fill_not_enqueued", aim_id=str(aim_id))
        return False
    await enqueue(
        "fill_aim_job",
        str(aim_id),
        attempt,
        *([waits, waiting] if waits else []),
        _job_id=f"fill:{aim_id}:{attempt}" + (f":w{waits}" if waits else ""),
        _defer_by=KERNEL_WAIT_S if waiting else max(delay_s, FILL_DELAYS_S[attempt - 1]),
    )
    log.info("compile.fill_queued", aim_id=str(aim_id), attempt=attempt)
    return True


async def kernels_down(kernels: Any) -> bool:
    try:
        await kernels.run("math", "generate", {"family": "stats.mean", "seed": 0, "surface": 0})
    except KernelUnavailableError:
        return True
    except KernelCallError:
        return False  # it answered
    return False


async def _wait_needed(kernels: Any, at: dict[str, str]) -> bool:
    """A job stopped during this check, or right after it, waits too: it costs no attempt."""
    at["step"] = "waiting"
    if await kernels_down(kernels):
        return True
    at["step"] = "filling"
    return False


async def run_fill(
    ctx: dict[str, Any],
    store: LearningStore,
    deps_for: Any,
    aim_id: uuid.UUID,
    attempt: int,
    waits: int = 0,
    waiting: bool = False,
) -> tuple[int, int] | None:
    """D-036: fill the "preparing" concepts of a partial map; (left, total) or None if not due."""
    at = {"step": "waiting" if waiting else "filling"}
    running: set[uuid.UUID] = ctx.setdefault("filling", set())  # made in startup, as "compiling"
    running.add(aim_id)
    try:
        return await _run_fill(ctx, store, deps_for, aim_id, attempt, waits, waiting, at)
    except (asyncio.CancelledError, Exception) as exc:
        # A job timeout, a worker restart, or a failed save. Jobs run once (max_tries), so
        # without this the concepts would say "Being prepared" for ever (D-110).
        log.error(
            "compile.fill_stopped",
            aim_id=str(aim_id),
            attempt=attempt,
            step=at["step"],
            error=type(exc).__name__,
        )
        try:
            if at["step"] != "decided":  # else what follows is already queued or saved
                await _end_stopped_fill(ctx, store, aim_id, attempt, waits, at["step"])
        except Exception:
            log.exception("compile.fill_stop_not_saved", aim_id=str(aim_id))
        raise
    finally:
        running.discard(aim_id)


async def _end_stopped_fill(
    ctx: dict[str, Any],
    store: LearningStore,
    aim_id: uuid.UUID,
    attempt: int,
    waits: int,
    step: str,
) -> None:
    """The next attempt, or after the last one the same end as any fill that gives up."""
    aim = await store.get_aim(aim_id)
    if aim is None or aim.status != "partial":
        return  # deleted, or the fill was saved before the job stopped
    if step == "waiting" and waits < KERNEL_WAITS:  # D-102: waiting uses up no attempt
        await enqueue_fill(ctx, aim_id, attempt, waits + 1, waiting=True)
        return
    if attempt < FILL_ATTEMPTS:
        await enqueue_fill(ctx, aim_id, attempt + 1, waits)
        return
    concepts = await store.concepts(aim_id)
    left, total = sum(c.preparing for c in concepts), len(concepts)
    graph = await store.aim_graph(aim_id)
    if graph is not None:
        left, total = await _release_misfits(
            store, aim_id, graph, {c.node_id for c in concepts if c.preparing}, (left, total)
        )
    msg, stage = await _give_up(store, aim_id, left, total)
    await events.publish(
        ctx["redis"], aim.user_id, events.compile_progress(aim_id, stage, msg, total)
    )


async def _release_misfits(
    store: LearningStore,
    aim_id: uuid.UUID,
    graph: dict[str, Any],
    node_ids: set[str],
    counts: tuple[int, int],
) -> tuple[int, int]:
    """D-108: the lesson of these is complete, only their exercise was wrong: a simple question
    from the map is better than a concept that stays closed. Returns the new (left, total)."""
    plain = plain_quiz(graph, node_ids)
    if not plain:
        return counts
    log.warning("compile.misfit_without_quiz", aim_id=str(aim_id), concepts=sorted(plain))
    return await store.fill_concepts(aim_id, plain, {})


async def _give_up(
    store: LearningStore, aim_id: uuid.UUID, left: int, total: int
) -> tuple[str, str]:
    if left == 0:
        await store.set_aim_status(aim_id, "ready")  # a partial map with nothing left to fill
        return "Your concept map is ready", "ready"
    log.error("compile.fill_gave_up", aim_id=str(aim_id), left=left, total=total)
    msg = gave_up_message(left, total)
    await store.set_aim_status(aim_id, "partial", msg)
    return msg, "partial"


async def _run_fill(
    ctx: dict[str, Any],
    store: LearningStore,
    deps_for: Any,
    aim_id: uuid.UUID,
    attempt: int,
    waits: int,
    waiting: bool,
    at: dict[str, str],
) -> tuple[int, int] | None:
    aim = await store.get_aim(aim_id)
    if aim is None or aim.status != "partial":
        return None  # deleted, recompiled or already complete
    graph = await store.aim_graph(aim.id)
    todo = [c.node_id for c in await store.concepts(aim.id) if c.preparing]
    if graph is None or not todo:
        return None
    deps = deps_for(aim, None)  # quiet: the learner sees one event when the fill ends
    deps.notes_to_hosted = await store.notes_to_hosted(aim.user_id)
    if waiting and waits < KERNEL_WAITS and await kernels_down(deps.kernels):
        log.warning("compile.fill_waits_for_kernels", aim_id=str(aim.id), waits=waits + 1)
        await enqueue_fill(ctx, aim.id, attempt, waits + 1, waiting=True)
        at["step"] = "decided"
        return None
    at["step"] = "filling"
    try:
        filled = await fill_concepts(deps, aim.text, graph, todo, upload_ids=aim.upload_ids)
    except Exception:
        log.exception("compile.fill_crashed", aim_id=str(aim.id), attempt=attempt)
        filled = None
    entries = filled.concepts if filled else {}
    left, total = await store.fill_concepts(aim.id, entries, filled.items if filled else {})
    log.info("compile.fill", aim_id=str(aim.id), attempt=attempt, filled=len(entries), left=left)
    if left and attempt >= FILL_ATTEMPTS:
        left, total = await _release_misfits(
            store, aim.id, graph, {*todo} - {*entries}, (left, total)
        )
    redis = ctx["redis"]
    if left == 0:
        msg, stage = "Your concept map is ready", "ready"
    elif (
        filled is not None
        and filled.blocked
        and waits < KERNEL_WAITS
        and (left == len(filled.blocked) or attempt >= FILL_ATTEMPTS)
        # a runner that answers but fails on one concept is no outage: normal attempts, or each
        # wait would run a full fill again and spend the model quota
        and await _wait_needed(deps.kernels, at)
    ):
        # D-102: an outage uses up no attempt, and concepts that need only the model do not wait
        # for it: they get their normal attempts first
        msg, stage = f"{left} of {total} concepts are still being prepared.", "partial"
        log.warning("compile.fill_waits_for_kernels", aim_id=str(aim.id), waits=waits + 1)
        await enqueue_fill(ctx, aim.id, attempt, waits + 1, waiting=True)
    elif attempt < FILL_ATTEMPTS:
        msg, stage = f"{left} of {total} concepts are still being prepared.", "partial"
        await enqueue_fill(ctx, aim.id, attempt + 1, waits)
    else:
        msg, stage = await _give_up(store, aim.id, left, total)
    at["step"] = "decided"
    await events.publish(redis, aim.user_id, events.compile_progress(aim.id, stage, msg, total))
    return left, total


def plain_quiz(graph: dict[str, Any], node_ids: set[str]) -> dict[str, dict[str, Any]]:
    """D-108: of these concepts, those with a maths exercise about something else, as quizzes."""
    labels = {n["id"]: n["label"] for n in graph["nodes"]}
    out = {}
    for c in graph["concepts"]:
        nid, task = c["node_id"], c.get("kernel_task") or {}
        if nid not in node_ids or task.get("kind") != "math":
            continue
        if family_fits(str(task.get("family")), labels[nid]):
            continue
        quiz = {"kind": "rubric", "rubric": [f"Explains {labels[nid]} correctly"]}
        out[nid] = {
            **c,
            "kernel_task": quiz,
            "oracle_binding": {"kind": "rubric", "kernel_id": None},
        }
    return out


async def fill_aim_job(
    ctx: dict[str, Any], aim_id: str, attempt: int = 1, waits: int = 0, waiting: bool = False
) -> str:
    make = compile_deps(ctx)

    def deps_for(aim: Any, progress: Any) -> Deps:
        return make(ctx["router"], aim, progress)  # type: ignore[no-any-return]

    out = await run_fill(ctx, ctx["store"], deps_for, uuid.UUID(aim_id), attempt, waits, waiting)
    return "skipped" if out is None else f"{out[0]} of {out[1]} left"


def compile_deps(ctx: dict[str, Any]) -> Any:
    """(router, aim) -> Deps for this worker: queues to the retrieval role, the shared cache."""

    def make(router: Router, aim: Any, progress: Any = None) -> Deps:
        return Deps(
            router=router,
            embedder=QueueEmbedder(ctx["redis"]),
            grounder=QueueGrounder(ctx["redis"], aim.id, aim.user_id),
            kernels=ctx["kernels"],
            cache=ctx["store"],
            progress=progress,
        )

    return make


async def compile_aim_job(ctx: dict[str, Any], aim_id: str) -> str:
    store: LearningStore = ctx["store"]
    make = compile_deps(ctx)

    def deps_for(aim: Any, progress: Any) -> Deps:
        return make(ctx["router"], aim, progress)  # type: ignore[no-any-return]

    result = await run_compile(ctx, store, deps_for, uuid.UUID(aim_id))
    return result.status if result else "missing"


async def sweep_stale_compiles(ctx: dict[str, Any]) -> int:
    """D-093: a job killed outright (out of memory, power cut) cannot mark its own aim."""
    n: int = await ctx["store"].fail_stale_compiles(
        STALE_COMPILE_S, STOPPED_MESSAGE, frozenset(ctx.get("compiling") or ())
    )
    if n:
        log.error("compile.stale_ended", aims=n)
    return n


RESOLVE_TRIES = 3
RESOLVE_RETRY_S = 60


def profiler_deps(ctx: dict[str, Any]) -> ProfilerDeps:
    async def publish(user_id: uuid.UUID, payload: str) -> None:
        await events.publish(ctx["redis"], user_id, payload)

    return ProfilerDeps(ctx["http"], ctx["router"], ctx["hobby_cache"], ctx["profiles"], publish)


async def resolve_hobby_job(
    ctx: dict[str, Any],
    user_id: str,
    hobby_id: str,
    text: str,
    category: str,
    qid: str | None = None,
) -> str:
    """FR-INT-10 / FR-PROF-4: link, tree and lean schema for one hobby. Wikimedia or model
    trouble is retried twice, a minute apart; after that the hobby stays "resolving" and the
    failure is logged (it is never marked not found)."""
    try:
        res = await resolve(
            profiler_deps(ctx), uuid.UUID(user_id), uuid.UUID(hobby_id), text, category, qid
        )
    except (httpx.HTTPError, WikipediaAPIError) as exc:
        tries = int(ctx.get("job_try", 1))
        log.warning("profiler.retry", hobby_id=hobby_id, error=type(exc).__name__, tries=tries)
        if tries < RESOLVE_TRIES:
            raise Retry(defer=RESOLVE_RETRY_S) from exc
        log.error("profiler.gave_up", hobby_id=hobby_id, error=type(exc).__name__)
        return "resolving"
    if res.refresh:
        log.info("profiler.refresh_due", hobby_id=hobby_id)  # the nightly pre-warm refreshes
    if res.status == "ready" and len(res.node_path) > 1:
        # FR-INT-3: the full schema follows in the background (queued after this learner's
        # other resolves, so onboarding stays fast)
        node = str(res.node_path[1])
        # not "fill:...", which the sweep for lost maps counts (D-127)
        await ctx["redis"].enqueue_job("fill_schema_job", node, _job_id=f"schema:{node}")
    return res.status


async def fill_schema_job(ctx: dict[str, Any], node_id: str) -> str:
    try:
        return await fill(profiler_deps(ctx), uuid.UUID(node_id))
    except (httpx.HTTPError, WikipediaAPIError, ValueError) as exc:
        log.warning("profiler.fill_failed", node=node_id, error=type(exc).__name__)
        return "failed"  # the lean schema stays; the next resolve of this node queues it again


async def deepen_hobby_job(ctx: dict[str, Any], user_id: str, hobby_id: str, node_id: str) -> str:
    """FR-PROF-2 "Go deeper": the next chips and the node's lean schema; retried like
    resolve_hobby_job, then left "resolving" and logged."""
    try:
        res = await deepen(
            profiler_deps(ctx), uuid.UUID(user_id), uuid.UUID(hobby_id), uuid.UUID(node_id)
        )
    except LookupError:
        log.warning("profiler.deepen_gone", hobby_id=hobby_id)  # removed meanwhile
        return "gone"
    except (httpx.HTTPError, WikipediaAPIError) as exc:
        tries = int(ctx.get("job_try", 1))
        log.warning("profiler.retry", hobby_id=hobby_id, error=type(exc).__name__, tries=tries)
        if tries < RESOLVE_TRIES:
            raise Retry(defer=RESOLVE_RETRY_S) from exc
        log.error("profiler.gave_up", hobby_id=hobby_id, error=type(exc).__name__)
        return "resolving"
    return res.status


LOST_AFTER_S = 300  # a map is saved first and its job queued just after
REQUEUES = 3  # a map that ends its worker each time is not tried for ever
REQUEUES_AT_ONCE = 2  # old maps must not fill the queue before a learner's new one
REQUEUE_DELAY_S = 120  # after a boot the model and the exercise runner need a moment
SWEEP_LOCK = "syncbud:sweep-lost-jobs"


async def _job_keys(redis: Any, name: str) -> list[Any]:
    """Queued, waiting for its time, or running: ARQ keeps the job's key until it ends."""
    return [k async for k in redis.scan_iter(match=f"arq:job:{name}*", count=1000)]


async def _queue_full(redis: Any) -> bool:
    """Maps and hobbies share the worker's two places, so they share the limit too."""
    jobs = [
        k for n in ("compile:", "fill:", "hobby:", "deepen:") for k in await _job_keys(redis, n)
    ]
    # a fill that only waits for the exercise runner (":w", D-102) is not work in the queue
    return sum(b":w" not in k for k in jobs) >= REQUEUES_AT_ONCE


async def sweep_lost_jobs(ctx: dict[str, Any]) -> int:
    """D-127: Redis keeps nothing on disk, so a reboot loses every queued job. Queue the maps again
    that still wait for one; after REQUEUES times, end them with the usual message."""
    if os.environ.get("SYNCBUD_LLM_CASSETTE"):
        return 0  # a browser test on recordings must not touch the maps that are really there
    redis, store = ctx["redis"], ctx["store"]
    # a second worker, or the missed runs ARQ makes up for after a sleep, must not count twice
    if not await redis.set(SWEEP_LOCK, "1", nx=True, ex=60):
        return 0
    n = 0
    for found, again in await store.unfinished_aims(LOST_AFTER_S):
        if str(found.user_id) == SYSTEM_USER_ID:
            continue  # a seed is compiled inside its own job and looks "queued" meanwhile
        if await _queue_full(redis):
            break
        try:
            n += await _queue_again(ctx, store, found.id, again)
        except Exception:  # the others still get their turn
            log.exception("compile.lost_job_not_queued", aim_id=str(found.id))
    return n


async def _queue_again(
    ctx: dict[str, Any], store: LearningStore, aim_id: uuid.UUID, again: int
) -> int:
    redis, running = ctx["redis"], {*(ctx.get("compiling") or ()), *(ctx.get("filling") or ())}
    if aim_id in running or await _job_keys(redis, f"compile:{aim_id}"):
        return 0
    if await _job_keys(redis, f"fill:{aim_id}"):
        return 0
    aim = await store.get_aim(aim_id)  # read after the check: its job may just have ended
    if aim is None or aim.status not in ("queued", "partial"):
        return 0
    if (aim.message or "").endswith(GAVE_UP):
        return 0
    if again >= REQUEUES:
        await _end_lost(ctx, store, aim)
        return 0
    name = f"{'compile' if aim.status == 'queued' else 'fill'}:{aim.id}"
    # counted before it is queued: a worker that dies right after cannot lose the count
    await store.record_job(aim.id, "queued", QUEUED_AGAIN, None, [])
    # ARQ refuses a job whose old result is still there (it keeps them for an hour)
    old = [k async for k in redis.scan_iter(match=f"arq:result:{name}*", count=1000)]
    if old:
        await redis.delete(*old)
    if aim.status == "queued":
        await redis.enqueue_job(
            "compile_aim_job", str(aim.id), _job_id=name, _defer_by=REQUEUE_DELAY_S
        )
    else:
        await enqueue_fill(ctx, aim.id, 1, delay_s=REQUEUE_DELAY_S)
    log.warning("compile.lost_job_queued_again", aim_id=str(aim.id), status=aim.status)
    return 1


HOBBY_LOCK = "syncbud:sweep-lost-hobbies"
HOBBY_TRIES_A_DAY = 3  # Wikipedia may be away for hours; the job itself tries 3 times as well
HOBBY_KEPT = timedelta(days=30)  # since the last change; a laptop can be off for weeks


async def sweep_lost_hobbies(ctx: dict[str, Any]) -> int:
    """D-128: the same for hobbies still being looked up, whose job a reboot lost."""
    if os.environ.get("SYNCBUD_LLM_CASSETTE") or os.environ.get("SYNCBUD_HTTP_CASSETTE"):
        return 0
    redis = ctx["redis"]
    if not await redis.set(HOBBY_LOCK, "1", nx=True, ex=60):
        return 0
    n = 0
    lost = timedelta(seconds=LOST_AFTER_S)
    for h in await ctx["profiles"].waiting_hobbies(lost, HOBBY_KEPT):
        if await _queue_full(redis):
            break
        try:
            n += await _look_up_again(ctx, h)
        except Exception:  # the others still get their turn
            log.exception("profiler.lost_job_not_queued", hobby_id=str(h.id))
    return n


async def sweep_lost_work(ctx: dict[str, Any]) -> int:
    """Maps first, then hobbies: side by side, both could find room for two more jobs."""
    return await sweep_lost_jobs(ctx) + await sweep_lost_hobbies(ctx)


async def _look_up_again(ctx: dict[str, Any], found: ProfileHobby) -> int:
    redis = ctx["redis"]
    if await _job_keys(redis, f"hobby:{found.id}") or await _job_keys(redis, f"deepen:{found.id}:"):
        return 0
    # read after the check: its job may just have ended, or the learner removed it
    h = next((x for x in await ctx["profiles"].hobbies(found.user_id) if x.id == found.id), None)
    if h is None or h.status != "resolving":
        return 0
    tries = f"syncbud:hobby-again:{h.id}"
    count = await redis.incr(tries)
    if count == 1:
        await redis.expire(tries, 86400)
    if count > HOBBY_TRIES_A_DAY:
        return 0
    if len(h.node_path) > 1:  # "Go deeper" had set the path already
        node = str(h.node_path[-1])
        args: list[str | None] = [str(h.id), node]
        name, job = f"deepen:{h.id}:{node}", "deepen_hobby_job"
    else:
        category = archetypes_category(h.node_path)
        name, job = f"hobby:{h.id}", "resolve_hobby_job"
        args = [str(h.id), h.asked_for or h.label, category, h.picked_qid]
    await redis.delete(f"arq:result:{name}")  # ARQ refuses a job whose old result is there
    await redis.enqueue_job(job, str(h.user_id), *args, _job_id=name, _defer_by=REQUEUE_DELAY_S)
    log.warning("profiler.lost_job_queued_again", hobby_id=str(h.id), job=job)
    return 1


async def _end_lost(ctx: dict[str, Any], store: LearningStore, aim: Any) -> None:
    if aim.status == "partial":
        await _end_stopped_fill(ctx, store, aim.id, FILL_ATTEMPTS, KERNEL_WAITS, "filling")
        return
    log.error("compile.lost_job_gave_up", aim_id=str(aim.id))
    await store.set_aim_status(aim.id, "failed", STOPPED_MESSAGE)
    await events.publish(
        ctx["redis"], aim.user_id, events.compile_progress(aim.id, "failed", STOPPED_MESSAGE, 0)
    )


async def startup(ctx: dict[str, Any]) -> None:
    # ARQ hands every job its own copy of ctx: only a set made here is shared with the sweep.
    ctx["compiling"], ctx["filling"] = set(), set()
    config = from_env()
    ctx["store"] = PostgresLearningStore.from_url(
        os.environ.get(
            "DATABASE_URL", "postgresql+asyncpg://syncbud:syncbud@localhost:5432/syncbud"
        )
    )
    ctx["router"] = Router(config, transport_from_env(config), RedisUsageStore(ctx["redis"]))
    ctx["kernels"] = HttpKernelClient(os.environ.get("KERNELS_URL", "http://kernels:8001"))
    db = os.environ.get(
        "DATABASE_URL", "postgresql+asyncpg://syncbud:syncbud@localhost:5432/syncbud"
    )
    ctx["profiles"] = PostgresProfileStore.from_url(db, pool_size=2)
    ctx["hobby_cache"] = PostgresHobbyCache.from_url(db, pool_size=2)
    ctx["http"] = client(http_transport())
    log.info("worker.started", role="compile", hosted=[p.name for p in config.hosted])


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["store"].dispose()
    await ctx["kernels"].aclose()
    await ctx["profiles"].dispose()
    await ctx["hobby_cache"].dispose()
    await ctx["http"].aclose()


class WorkerSettings:
    functions: ClassVar[list[Any]] = [
        ping,
        compile_aim_job,
        func(fill_aim_job, timeout=FILL_JOB_TIMEOUT_S),  # D-036
        func(resolve_hobby_job, max_tries=RESOLVE_TRIES),  # LLM-backed: shares max_jobs = 2
        func(deepen_hobby_job, max_tries=RESOLVE_TRIES),
        func(fill_schema_job, max_tries=1),
        func(seed_aims_job, timeout=SEED_JOB_TIMEOUT_S),  # `make seed-aims`
        func(prewarm_hobbies_job, timeout=PREWARM_JOB_TIMEOUT_S),  # FR-HOB-10
    ]
    # ADR-009: nightly aim seeds at 03:00 UTC, one seed at a time within a time budget.
    cron_jobs: ClassVar[list[Any]] = [
        cron(seed_aims_job, hour={3}, minute={0}, timeout=SEED_JOB_TIMEOUT_S, unique=True),
        cron(sweep_stale_compiles, minute=set(range(0, 60, 10)), unique=True),
        # FR-HOB-10: hobby seeds at 23:30 UTC; the default 3 h budget ends at 02:30, before
        # the aim seeds at 03:00 (a seed still running then finishes alongside)
        cron(
            prewarm_hobbies_job,
            hour={23},
            minute={30},
            timeout=PREWARM_JOB_TIMEOUT_S,
            unique=True,
        ),
        cron(sweep_lost_work, minute=set(range(5, 60, 10)), unique=True, run_at_startup=True),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = arq_redis_settings()
    health_check_interval = 10
    max_jobs = 2  # FR-INT-10: at most 2 LLM-backed jobs at a time
    job_timeout = JOB_TIMEOUT_S
    max_tries = 1
