"""FR-INT-10: the resolve job retries Wikimedia trouble, then gives up loudly."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from arq import Retry
from syncbud_core.profiler.pipeline import Resolution
from syncbud_worker import main


async def test_FR_INT_10_resolve_job_retries_then_leaves_the_hobby_resolving(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def down(*a: Any) -> Resolution:
        raise httpx.ConnectError("wikipedia unreachable")

    monkeypatch.setattr(main, "resolve", down)
    monkeypatch.setattr(main, "profiler_deps", lambda ctx: None)
    args = (str(uuid.uuid4()), str(uuid.uuid4()), "chess", "games")
    with pytest.raises(Retry):
        await main.resolve_hobby_job({"job_try": 1}, *args)
    assert await main.resolve_hobby_job({"job_try": main.RESOLVE_TRIES}, *args) == "resolving"


async def test_FR_INT_10_resolve_job_returns_the_status(monkeypatch: pytest.MonkeyPatch) -> None:
    async def ok(*a: Any) -> Resolution:
        return Resolution("ready", [uuid.uuid4()], "Chess")

    monkeypatch.setattr(main, "resolve", ok)
    monkeypatch.setattr(main, "profiler_deps", lambda ctx: None)
    out = await main.resolve_hobby_job({}, str(uuid.uuid4()), str(uuid.uuid4()), "chess", "games")
    assert out == "ready"
    fns = {getattr(f, "name", getattr(f, "__name__", "")): f for f in main.WorkerSettings.functions}
    assert fns["resolve_hobby_job"].max_tries == main.RESOLVE_TRIES
    assert fns["deepen_hobby_job"].max_tries == main.RESOLVE_TRIES
    assert main.WorkerSettings.max_jobs == 2


def test_FR_HOB_10_prewarm_runs_nightly_within_its_budget() -> None:
    from syncbud_worker import prewarm

    crons = [c for c in main.WorkerSettings.cron_jobs if "prewarm" in c.name]
    assert len(crons) == 1 and crons[0].hour == {23}
    assert prewarm.PREWARM_JOB_TIMEOUT_S > prewarm.PREWARM_BUDGET_S


def test_FR_HOB_10_prewarm_never_uses_the_hosted_tiers(monkeypatch: pytest.MonkeyPatch) -> None:
    from syncbud_core.llm import Router
    from syncbud_core.llm.config import Provider, RouterConfig
    from syncbud_core.profiler.pipeline import ProfilerDeps
    from syncbud_worker import prewarm

    hosted = Provider("groq", "groq/x", hosted=True, key_env="GROQ_API_KEY")
    local = Provider("l", "ollama_chat/t", hosted=False)
    router = Router(RouterConfig(local=local, hosted=(hosted,)), None)  # type: ignore[arg-type]
    deps: Any = ProfilerDeps(None, router, None, None, None)  # type: ignore[arg-type]
    monkeypatch.setattr(main, "profiler_deps", lambda ctx: deps)
    assert prewarm.local_deps({}).router.config.hosted == ()
