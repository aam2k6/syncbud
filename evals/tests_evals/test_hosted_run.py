"""D-039: hosted eval runs count calls by model, stop before the daily quota, never use local."""

from __future__ import annotations

import pathlib
from typing import Any

import pytest
from syncbud_core.llm.usage import CUTOFF, units_key, window_key

from evals.harness import TOKENS_PER_CALL, CountingTransport, build_router, hosted_headroom


class _Echo:
    async def complete(self, req: Any) -> str:
        return "ok"


class _Req:
    def __init__(self, model: str) -> None:
        self.model = model


async def test_D_039_counting_transport_counts_calls_by_model() -> None:
    t = CountingTransport(_Echo())
    for m in ["groq/a", "groq/a", "cloudflare/b"]:
        await t.complete(_Req(m))
    assert t.take() == {"groq/a": 2, "cloudflare/b": 1}
    assert t.take() == {}


async def test_D_039_strong_mode_is_gpt_oss_120b_only_without_local_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    import evals.harness

    monkeypatch.setattr(evals.harness, "USAGE_DIR", tmp_path)  # never the real daily counts
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "t")  # Cloudflare's own name for the key
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a")
    monkeypatch.delenv("CLOUDFLARE_API_KEY", raising=False)
    router, _ = build_router("ollama_chat/m", "replay", "strong")
    assert [p.name for p in router.config.hosted] == ["groq-oss120", "cf-oss120"]
    assert router.config.ollama_url == "http://127.0.0.1:9"  # local is unreachable on purpose
    # D-061: a fresh day is bound by tokens / neurons, not by requests
    first_guess = [
        min(
            int(p.rpd * CUTOFF),
            int(p.units_day * CUTOFF) / (TOKENS_PER_CALL * (p.unit_in + p.unit_out) / 2),
        )
        for p in router.config.hosted
    ]
    assert (
        await hosted_headroom(router)
        == int(sum(first_guess))
        < sum(int(p.rpd * CUTOFF) for p in router.config.hosted)
    )
    # after calls, units per call come from the day's own calls: 10 Groq calls of 8K tokens
    key, ttl = window_key("groq-oss120", "day")
    await router.usage.incrby(key, 10, ttl)
    ukey, uttl = units_key("groq-oss120")
    await router.usage.incrby(ukey, 80_000, uttl)
    assert await hosted_headroom(router) == int((160_000 - 80_000) / 8_000 + first_guess[1])


async def test_D_039_daily_counts_persist_per_utc_date_and_are_shared(tmp_path: Any) -> None:
    from syncbud_core.llm.usage import FileUsageStore

    now = 1_797_984_000.0 + 3600  # 2026-12-23 01:00 UTC
    key, ttl = window_key("groq-oss120", "day", now)
    a, b = FileUsageStore(tmp_path), FileUsageStore(tmp_path)  # two runs, or a restart
    assert await a.incr(key, ttl) == 1
    assert await b.incr(key, ttl) == 2
    assert await FileUsageStore(tmp_path).get(key) == 2
    assert (tmp_path / "2026-12-23.json").exists()
    minute, mttl = window_key("groq-oss120", "minute", now)
    await a.incr(minute, mttl)
    assert await b.get(minute) == 0  # minute pacing stays per process


async def test_D_039_cassette_replays_use_no_quota(tmp_path: Any) -> None:
    from syncbud_core.llm.cassette import Cassette, CassetteTransport, chat_key
    from syncbud_core.llm.transport import ChatRequest

    req = ChatRequest(
        model="groq/m", messages=[{"role": "user", "content": "x"}], schema_name="S", json_schema={}
    )
    cas = Cassette(tmp_path / "c.json", "auto")
    cas.put(chat_key(req), {"schema": "S", "model": "groq/m", "text": "{}"})
    t = CountingTransport(CassetteTransport(None, cas))
    reply = await t.complete(req)
    assert reply.replayed and t.take() == {"replayed": 1}


def test_D_039_a_run_stopped_by_quota_is_partial_never_the_recall() -> None:
    from evals.harness import summarise_aims

    done = {"id": "a", "status": "ready", "seconds": 10.0, "recall": 0.8, "details_complete": 1.0}
    skipped = {"id": "b", "status": "not_run", "notes": ["hosted quota spent for today"]}
    s = summarise_aims([done, skipped])
    assert s["partial"] == "partial (1/2 aims)"
    assert s["mean_recall"] is None and s["recall_met"] is None
    assert s["partial_mean_recall"] == 0.8 and s["median_seconds"] == 10.0
    full = summarise_aims([done])
    assert "partial" not in full and full["mean_recall"] == 0.8
    subset = summarise_aims([done], total=15)  # --aims a,b: a subset is partial too
    assert subset["partial"] == "partial (1/15 aims)" and subset["mean_recall"] is None


def test_D_039_replays_never_touch_the_shared_daily_counts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from syncbud_core.llm.usage import FileUsageStore

    import evals.harness

    monkeypatch.setattr(evals.harness, "USAGE_DIR", tmp_path)
    monkeypatch.setenv("GROQ_API_KEY", "k")
    replay, _ = build_router("ollama_chat/m", "replay", "strong")
    record, _ = build_router("ollama_chat/m", "record", "strong")
    assert not isinstance(replay.usage, FileUsageStore)
    assert isinstance(record.usage, FileUsageStore)


def test_D_039_a_local_runs_judge_counts_in_the_shared_daily_file(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from syncbud_core.llm.usage import FileUsageStore

    import evals.harness
    from evals.harness import judge_usage

    monkeypatch.setattr(evals.harness, "USAGE_DIR", tmp_path)
    store = judge_usage(object(), None)
    assert isinstance(store, FileUsageStore) and store.dir == tmp_path

    class R:
        usage = "the compile router's counter"

    assert judge_usage(R(), "strong") == R.usage


def test_D_042_prompt_pin_reruns_an_older_version(monkeypatch: pytest.MonkeyPatch) -> None:
    from syncbud_core import prompts
    from syncbud_core.compiler.pipeline import SKELETON_ASK

    from evals.harness import pin_prompts

    monkeypatch.setattr(prompts, "VERSIONS", dict(prompts.VERSIONS))
    used = pin_prompts(["skeleton=1"])
    assert used["skeleton"] == 1 and SKELETON_ASK[1] == 20
    assert (
        "5 to 20 concepts"
        in prompts.render("skeleton", max_concepts=20, data={"aim": "a", "sources": ""})[0][
            "content"
        ]
    )
    with pytest.raises(SystemExit):
        pin_prompts(["skeleton=9"])
    with pytest.raises(SystemExit):
        pin_prompts(["nope=1"])
    assert set(SKELETON_ASK) >= set(range(1, prompts.VERSIONS["skeleton"] + 1))


def test_D_041_effort_ab_changes_both_providers_and_nothing_else() -> None:
    from evals.harness import strong_chain
    from evals.matcher import judge_chain

    low, medium = strong_chain("low"), strong_chain("medium")
    assert low == judge_chain()
    assert medium.count("reasoning_effort=medium") == 2 and "reasoning_effort=low" not in medium
    assert medium.replace("medium", "low") == low


def test_D_102_the_target_is_not_met_when_an_aim_failed() -> None:
    from evals.harness import summarise_aims

    good = {"id": "a", "status": "ready", "seconds": 1.0, "recall": 0.95, "details_complete": 1.0}
    failed = {"id": "b", "status": "failed", "seconds": 1.0}
    assert summarise_aims([good])["recall_met"] is True
    s = summarise_aims([good, failed])
    assert s["recall_met"] is False and s["not_ready"] == ["b"]


def test_D_102_aims_not_run_are_named_in_every_summary(capsys: Any, tmp_path: pathlib.Path) -> None:
    import json

    from evals.harness import summarise_aims
    from evals.summarize import main

    good = {"id": "a", "status": "ready", "seconds": 1.0, "recall": 0.95, "details_complete": 1.0}
    aims = summarise_aims([good, {"id": "b", "status": "not_run"}])
    assert aims["not_ready"] == ["b"]
    report = {"model": "m", "suites": {"aims": {**aims, "cases": [good, {"id": "b"}]}}}
    (tmp_path / "r.json").write_text(json.dumps(report))
    main([str(tmp_path / "r.json")])
    assert "m: left out of recall: b" in capsys.readouterr().out


async def test_D_102_rescore_names_aims_not_run(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    from evals import rescore

    monkeypatch.setattr(rescore, "ROOT", tmp_path / "evals")
    monkeypatch.setattr(rescore, "golden_aims", dict)
    path = tmp_path / "r.json"
    cases = [{"id": "x", "status": "not_run"}, {"id": "y", "status": "failed"}]
    path.write_text(json.dumps({"model": "m", "suites": {"aims": {"cases": cases}}}))
    out = await rescore.rescore_report(None, None, path)  # type: ignore[arg-type]
    assert out["not_ready"] == ["x", "y"]


def test_D_108_a_replay_with_a_missing_quiz_fails() -> None:
    from evals.harness import summarise_aims

    row = {"id": "a", "status": "ready", "recall": 1.0, "map_size": 5, "precision": 1.0}
    row |= {"details_complete": 1.0, "seconds": 1.0}
    ok, lost = summarise_aims([{**row, "no_quiz": 0}], replay=True), [{**row, "no_quiz": 2}]
    assert ok["passed"] is True and ok["no_quiz"] == 0
    out = summarise_aims(lost, replay=True)
    assert out["passed"] is False and out["no_quiz"] == 2
    assert summarise_aims(lost)["passed"] is True  # reported, not gated, in a live run
