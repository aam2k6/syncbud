from __future__ import annotations

import asyncio
import json
import pathlib
import time
from typing import Any

import httpx
import pytest
from pydantic import ValidationError
from syncbud_core.llm import LLMError, Router
from syncbud_core.llm.cassette import (
    Cassette,
    CassetteHTTPTransport,
    CassetteMissError,
    CassetteTransport,
)
from syncbud_core.llm.config import Provider, RouterConfig, from_env, parse_hosted
from syncbud_core.llm.router import _why, grammar_schema
from syncbud_core.llm.transport import ChatReply, ChatRequest
from syncbud_core.llm.usage import MemoryUsageStore, units_key, window_key
from syncbud_schemas._schema_files import load_schema
from syncbud_schemas.compiler.SafetyVerdict import SafetyVerdict

SCHEMA = load_schema("compiler/SafetyVerdict.json")
OK = json.dumps({"verdict": "allow", "category": "none"})
MSGS = [{"role": "user", "content": "x"}]
LOCAL = Provider("local", "ollama_chat/test", hosted=False)
HOSTED = Provider("hosted", "groq/test", hosted=True, rpm=10, rpd=100)


class Scripted:
    """Replies per model from a script; each entry is text, an exception, or a delay."""

    def __init__(self, script: dict[str, list[Any]]) -> None:
        self.script = script
        self.calls: list[ChatRequest] = []

    async def complete(self, req: ChatRequest) -> ChatReply:
        self.calls.append(req)
        step = self.script[req.model].pop(0)
        if isinstance(step, float):
            await asyncio.sleep(step)
            return ChatReply(OK)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, ChatReply):
            return step
        return ChatReply(step)


def router(script: dict[str, list[Any]], **cfg: Any) -> tuple[Router, Scripted]:
    t = Scripted(script)
    return Router(RouterConfig(local=LOCAL, hosted=(HOSTED,), **cfg), t), t


async def test_structured_output_is_validated() -> None:
    r, t = router({"groq/test": [OK]})
    res = await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS)
    assert res.value.verdict == "allow" and res.provider == "hosted" and not res.repaired
    assert t.calls[0].json_schema == grammar_schema(SCHEMA)


async def test_one_repair_retry_with_errors() -> None:
    bad = json.dumps({"verdict": "maybe", "category": "none"})
    r, t = router({"groq/test": [bad, "```json\n" + OK + "\n```"]})
    res = await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS)
    assert res.repaired and len(t.calls) == 2
    assert "did not match" in t.calls[1].messages[-1]["content"]
    assert "verdict" in t.calls[1].messages[-1]["content"]


async def test_invalid_twice_falls_back_to_local() -> None:
    r, _ = router({"groq/test": ["nope", "{}"], "ollama_chat/test": [OK]})
    res = await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS)
    assert res.provider == "local" and res.attempts[0] == "hosted:invalid"


async def test_NFR_REL_1_hosted_hang_falls_back_within_budget() -> None:
    r, _ = router({"groq/test": [30.0], "ollama_chat/test": [OK]}, hosted_budget_s=0.3)
    start = time.monotonic()
    res = await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS)
    assert res.provider == "local" and time.monotonic() - start < 1.0
    assert res.attempts[0] == "hosted:timeout"


def test_NFR_REL_1_default_budget_is_under_ten_seconds() -> None:
    assert from_env({}).hosted_budget_s < 10


async def test_NFR_REL_1_hosted_error_falls_back() -> None:
    r, _ = router({"groq/test": [RuntimeError("429")], "ollama_chat/test": [OK]})
    assert (await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS)).provider == "local"


async def test_all_providers_fail_raises() -> None:
    r, _ = router({"groq/test": [RuntimeError("x")], "ollama_chat/test": [RuntimeError("y")]})
    with pytest.raises(LLMError, match="hosted:error"):
        await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS)


async def test_NFR_COST_1_cutoff_at_80_percent() -> None:
    r, _ = router({"groq/test": [OK] * 20, "ollama_chat/test": [OK] * 20})
    providers = [
        (await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS)).provider
        for _ in range(10)
    ]
    assert providers[:8] == ["hosted"] * 8  # rpm 10 -> cut off at 8
    assert providers[8:] == ["local", "local"]
    key, _ = window_key("hosted", "minute")
    assert await r.usage.get(key) == 8


async def test_allow_hosted_false_uses_local_only() -> None:
    r, _ = router({"ollama_chat/test": [OK]})
    assert (
        await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS, allow_hosted=False)
    ).provider == "local"


def test_hosted_providers_need_their_key() -> None:
    spec = "groq|groq/llama-3.3-70b-versatile|30|1000|GROQ_API_KEY"
    assert parse_hosted(spec)[0].rpm == 30
    assert from_env({"SYNCBUD_LLM_HOSTED": spec}).hosted == ()
    assert len(from_env({"SYNCBUD_LLM_HOSTED": spec, "GROQ_API_KEY": "k"}).hosted) == 1


async def test_cassette_replay_and_miss(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "c.json"
    inner = Scripted({"ollama_chat/test": [OK]})
    rec = CassetteTransport(inner, Cassette(path, "record"))
    req = ChatRequest("ollama_chat/test", MSGS, "SafetyVerdict", SCHEMA)
    assert (await rec.complete(req)).text == OK
    replay = CassetteTransport(None, Cassette(path, "replay"))
    assert (await replay.complete(req)).text == OK
    changed = ChatRequest(
        "ollama_chat/test", [{"role": "user", "content": "y"}], "SafetyVerdict", SCHEMA
    )
    with pytest.raises(CassetteMissError):
        await replay.complete(changed)


async def test_http_cassette(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "h.json"
    live = httpx.MockTransport(lambda req: httpx.Response(200, json={"q": req.url.params["q"]}))
    async with httpx.AsyncClient(
        transport=CassetteHTTPTransport(Cassette(path, "record"), live)
    ) as c:
        assert (await c.get("https://example.test/s", params={"q": "a"})).json() == {"q": "a"}
    async with httpx.AsyncClient(transport=CassetteHTTPTransport(Cassette(path, "replay"))) as c:
        assert (await c.get("https://example.test/s", params={"q": "a"})).json() == {"q": "a"}
        with pytest.raises(CassetteMissError):
            await c.get("https://example.test/s", params={"q": "b"})


async def test_http_cassette_keep_filter_skips_error_replies(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "h.json"
    live = httpx.MockTransport(lambda req: httpx.Response(200, json={"error": {"code": "busy"}}))
    cassette = Cassette(path, "auto")
    keep = lambda status, body: "error" not in body  # noqa: E731
    async with httpx.AsyncClient(transport=CassetteHTTPTransport(cassette, live, keep)) as c:
        await c.get("https://example.test/s")
    assert cassette.get(_key_for("https://example.test/s")) is None and not path.exists()


def _key_for(url: str) -> str:
    from syncbud_core.llm.cassette import _key

    return _key({"method": "GET", "url": url})


async def test_memory_usage_store() -> None:
    s = MemoryUsageStore()
    assert await s.incr("k", 10) == 1 and await s.get("k") == 1


async def test_local_calls_fit_the_context_window() -> None:
    t = Scripted({"ollama_chat/test": [OK, OK]})
    r = Router(RouterConfig(LOCAL, local_ctx=4096), t)
    await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS, max_tokens=2048)
    long = [{"role": "user", "content": "x" * 9000}]  # ~3000 tokens of prompt
    await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, long, max_tokens=4096)
    first, second = t.calls
    assert first.max_tokens == 2048 and first.extra == {"num_ctx": 4096}
    assert 256 <= second.max_tokens < 4096 - 3000


def test_ADR_002_D_038_hosted_chain_keeps_gpt_oss_120b_first_on_both_providers() -> None:
    assert from_env({}).hosted == ()  # no keys: local only
    groq = from_env({"GROQ_API_KEY": "k"}).hosted
    assert [p.name for p in groq] == ["groq-oss120", "groq-qwen", "groq-oss20"]
    half = {"CLOUDFLARE_API_KEY": "k"}  # the account id is needed too
    assert from_env(half).hosted == ()
    both = from_env({"GROQ_API_KEY": "k", **half, "CLOUDFLARE_ACCOUNT_ID": "a"}).hosted
    # D-038: the same strong model on Cloudflare comes before the weaker Groq models
    assert [p.name for p in both] == ["groq-oss120", "cf-oss120", "groq-qwen", "groq-oss20"]
    cf = both[1]
    assert cf.model == "openai/@cf/openai/gpt-oss-120b" and cf.rpd == 100  # D-039, D-041
    assert dict(cf.params)["reasoning_effort"] == "low"
    assert from_env({"GROQ_API_KEY": "k", "SYNCBUD_LLM_HOSTED": "none"}).hosted == ()
    # Cloudflare's own name for the credential works too
    token = {"CLOUDFLARE_API_TOKEN": "t", "CLOUDFLARE_ACCOUNT_ID": "a"}
    assert [p.name for p in from_env(token).hosted] == ["cf-oss120"]


def test_local_ctx_from_env() -> None:
    assert from_env({"SYNCBUD_LLM_LOCAL_CTX": "8192"}).local_ctx == 8192
    assert from_env({}).local_ctx == 4096


async def test_grammar_drops_patterns_but_replies_are_still_validated() -> None:
    from syncbud_schemas.compiler.GraphSkeleton import GraphSkeleton

    full = load_schema("compiler/GraphSkeleton.json")
    g = grammar_schema(full)
    assert "pattern" not in json.dumps(g) and "pattern" in json.dumps(full)
    assert "maxLength" not in json.dumps(g) and "maxLength" in json.dumps(full)
    assert g["properties"]["concepts"]["maxItems"] == 40

    def reply(label: str) -> str:
        concepts = [{"label": f"{label} {i}", "summary": "s"} for i in range(3)]
        return json.dumps({"concepts": concepts, "failure_modes": [], "prereqs": []})

    # The grammar omits patterns, yet a URL in a label fails validation and gets repaired.
    t = Scripted({"ollama_chat/test": [reply("see http://evil.example"), reply("Prior")]})
    res = await Router(RouterConfig(LOCAL), t).structured(
        GraphSkeleton, "GraphSkeleton", full, MSGS
    )
    assert "pattern" not in json.dumps(t.calls[0].json_schema)
    assert res.repaired and res.value.concepts[0].label == "Prior 0"


async def test_local_json_mode_puts_the_schema_in_the_prompt_in_declared_order() -> None:
    from syncbud_schemas.compiler.RubricItems import RubricItems

    full = load_schema("compiler/RubricItems.json")
    item = {"prompt": "Q", "choices": ["a", "b", "c"], "correct": 1, "why": "w"}
    t = Scripted({"ollama_chat/test": [json.dumps({"items": [item] * 3})]})
    sys_msgs = [{"role": "system", "content": "Write items."}, *MSGS]
    res = await Router(RouterConfig(LOCAL), t).structured(
        RubricItems, "RubricItems", full, sys_msgs
    )
    call = t.calls[0]
    assert call.json_mode == "object" and res.value.items[0].correct == 1
    system = call.messages[0]["content"]
    assert system.startswith("Write items.") and "JSON Schema" in system
    # llama.cpp grammars sort keys (answer before question); the prompt keeps our order.
    assert system.index('"prompt"') < system.index('"choices"') < system.index('"correct"')
    assert '"pattern"' not in system and len(call.messages) == 2


async def test_hosted_and_schema_mode_keep_the_grammar() -> None:
    r, t = router({"groq/test": [OK]})
    await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS)
    assert t.calls[0].json_mode == "schema" and t.calls[0].messages == MSGS
    t2 = Scripted({"ollama_chat/test": [OK]})
    await Router(RouterConfig(LOCAL, local_format="schema"), t2).structured(
        SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS
    )
    assert t2.calls[0].json_mode == "schema"


def test_local_format_from_env() -> None:
    assert from_env({}).local_format == "object"
    assert from_env({"SYNCBUD_LLM_LOCAL_FORMAT": "schema"}).local_format == "schema"
    assert from_env({"SYNCBUD_LLM_LOCAL_FORMAT": "bogus"}).local_format == "object"


def test_json_mode_changes_the_cassette_key() -> None:
    from syncbud_core.llm.cassette import chat_key

    base = ChatRequest("m", MSGS, "S", SCHEMA)
    obj = ChatRequest("m", MSGS, "S", SCHEMA, json_mode="object")
    assert chat_key(base) != chat_key(obj)


async def test_json_mode_repair_retry_uses_the_grammar() -> None:
    bad = json.dumps({"verdict": "neutral_skin", "category": "horror"})
    t = Scripted({"ollama_chat/test": [bad, OK]})
    res = await Router(RouterConfig(LOCAL), t).structured(
        SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS
    )
    assert res.repaired and [c.json_mode for c in t.calls] == ["object", "schema"]


async def test_long_local_reply_is_repaired_afresh_without_echo() -> None:
    from syncbud_core.llm.router import REPAIR_ECHO_MAX

    long_bad = json.dumps({"verdict": "allow", "category": "x" * REPAIR_ECHO_MAX})
    t = Scripted({"ollama_chat/test": [long_bad, OK]})
    sys_msgs = [{"role": "system", "content": "Gate."}, *MSGS]
    res = await Router(RouterConfig(LOCAL), t).structured(
        SafetyVerdict, "SafetyVerdict", SCHEMA, sys_msgs
    )
    retry = t.calls[1]
    assert res.repaired and retry.json_mode == "schema"
    assert all(m["role"] != "assistant" for m in retry.messages)
    assert retry.messages[0]["content"] == "Gate." and "category" in retry.messages[-1]["content"]
    first_system = t.calls[0].messages[0]["content"]
    assert '"description"' not in first_system.split("JSON Schema", 1)[1][:40]


def test_hosted_spec_with_params() -> None:
    (p,) = parse_hosted(
        "groq-oss|groq/openai/gpt-oss-120b|10|100|GROQ_API_KEY|reasoning_effort=low"
    )
    assert p.rpm == 10 and p.rpd == 100 and p.key_env == "GROQ_API_KEY"
    assert p.params == (("reasoning_effort", "low"),)
    assert parse_hosted("a|m")[0].params == ()


async def test_hosted_params_reach_the_request() -> None:
    hosted = Provider("h", "groq/test", True, params=(("reasoning_effort", "low"),))
    t = Scripted({"groq/test": [OK]})
    await Router(RouterConfig(LOCAL, hosted=(hosted,)), t).structured(
        SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS
    )
    assert t.calls[0].extra == {"reasoning_effort": "low"}


def test_compiler_schemas_qualify_for_strict_mode() -> None:
    import glob

    from syncbud_core.llm.transport import strict_compatible

    files = glob.glob(
        str(pathlib.Path(__file__).parents[3] / "packages/schemas/json/compiler/*.json")
    )
    assert files
    for f in files:
        assert strict_compatible(grammar_schema(json.loads(pathlib.Path(f).read_text()))), f
    assert not strict_compatible({"type": "object", "properties": {"a": {}}, "required": []})


class Clock:
    def __init__(self, t: float = 1_000_020.0) -> None:
        self.t = t
        self.slept: list[float] = []

    def now(self) -> float:
        return self.t

    async def sleep(self, s: float) -> None:
        self.slept.append(s)
        self.t += s


def _clocked(
    script: dict[str, list[Any]], rpm: int | None = 10, rpd: int | None = 100
) -> tuple[Router, Scripted, Clock]:
    p = Provider("groq", "groq/test", True, rpm=rpm, rpd=rpd)
    t = Scripted(script)
    r = Router(RouterConfig(LOCAL, hosted=(p,)), t)
    c = Clock()
    r._now = c.now
    r._sleep = c.sleep  # type: ignore[assignment]
    return r, t, c


async def test_ADR_009_background_calls_wait_for_the_minute_window() -> None:
    r, _, c = _clocked({"groq/test": [OK] * 9, "ollama_chat/test": [OK]})
    for _ in range(8):  # 80% of 10 rpm
        assert (await r.structured(SafetyVerdict, "S", SCHEMA, MSGS)).provider == "groq"
    # the loop (no wait) falls back to local at once
    assert (await r.structured(SafetyVerdict, "S", SCHEMA, MSGS)).provider == "local"
    # a compile call waits for the next minute instead
    res = await r.structured(SafetyVerdict, "S", SCHEMA, MSGS, quota_wait_s=90)
    assert res.provider == "groq" and c.slept and 0 < c.slept[0] <= 61


async def test_ADR_009_no_wait_when_the_day_is_used_up() -> None:
    r, _, c = _clocked({"groq/test": [OK] * 2, "ollama_chat/test": [OK]}, rpm=None, rpd=2)
    await r.structured(SafetyVerdict, "S", SCHEMA, MSGS)
    res = await r.structured(SafetyVerdict, "S", SCHEMA, MSGS, quota_wait_s=90)
    assert res.provider == "local" and c.slept == []


class RateLimitError(Exception):
    status_code = 429


async def test_ADR_009_429_is_retried_once_within_the_wait_budget() -> None:
    r, _, c = _clocked({"groq/test": [RateLimitError(), OK], "ollama_chat/test": [OK]})
    res = await r.structured(SafetyVerdict, "S", SCHEMA, MSGS, quota_wait_s=90)
    assert res.provider == "groq" and c.slept == [20.0] and "ok(after 429)" in res.attempts[-1]
    r2, _, c2 = _clocked({"groq/test": [RateLimitError()], "ollama_chat/test": [OK]})
    assert (await r2.structured(SafetyVerdict, "S", SCHEMA, MSGS)).provider == "local"
    assert c2.slept == []


async def test_NFR_COST_1_D_030_a_refused_request_does_not_count() -> None:
    # The judge re-score (2026-12-22): 429s counted toward the 80% cut-off, so the router
    # dropped Groq for the rest of the UTC day although Groq had served few requests.
    r, _, _ = _clocked(
        {"groq/test": [RateLimitError()] * 3 + [OK] * 2, "ollama_chat/test": [OK] * 4},
        rpm=None,
        rpd=2,
    )
    for _ in range(3):
        assert (await r.structured(SafetyVerdict, "S", SCHEMA, MSGS)).provider == "local"
    assert (await r.structured(SafetyVerdict, "S", SCHEMA, MSGS)).provider == "groq"
    # served requests still count: 1 of rpd=2 (80% -> 1) uses the day up
    assert (await r.structured(SafetyVerdict, "S", SCHEMA, MSGS)).provider == "local"


class InternalServerError(Exception):
    """Shaped like litellm's: Ollama's HTTP 500 when its llama-server runner was killed."""

    status_code = 500


async def test_NFR_REL_1_local_runner_restart_is_retried_once() -> None:
    # big-o (2026-12-21): one 500 from a killed runner failed a whole compile (D-024).
    r, t, c = _clocked({"ollama_chat/test": [InternalServerError(), OK]})
    res = await r.structured(SafetyVerdict, "S", SCHEMA, MSGS, allow_hosted=False)
    assert res.provider == "local" and res.attempts == ["local:ok(after restart)"]
    assert c.slept == [5.0] and len(t.calls) == 2


async def test_NFR_REL_1_local_retry_is_once_and_only_for_server_errors() -> None:
    r, _, _ = _clocked({"ollama_chat/test": [InternalServerError(), InternalServerError()]})
    with pytest.raises(LLMError, match=r"local:error\(InternalServerError\)"):
        await r.structured(SafetyVerdict, "S", SCHEMA, MSGS, allow_hosted=False)
    r2, t2, c2 = _clocked({"ollama_chat/test": [ValueError("bad request")]})
    with pytest.raises(LLMError):
        await r2.structured(SafetyVerdict, "S", SCHEMA, MSGS, allow_hosted=False)
    assert c2.slept == [] and len(t2.calls) == 1


class SlowLocal:
    """A runner that serves one call at a time, like Ollama with OLLAMA_NUM_PARALLEL=1."""

    def __init__(self, seconds: float) -> None:
        self.seconds, self.busy, self.overlap = seconds, False, False

    async def complete(self, req: ChatRequest) -> ChatReply:
        self.overlap |= self.busy
        self.busy = True
        await asyncio.sleep(self.seconds)
        self.busy = False
        return ChatReply(OK)


async def test_D_031_queued_local_calls_do_not_time_out_while_waiting() -> None:
    # ADR-007 run (2026-12-22): parallel detail batches queued in Ollama and hit the 180 s
    # timeout before they were served; 13 calls were lost and retried.
    t = SlowLocal(0.3)
    r = Router(RouterConfig(LOCAL, local_timeout_s=0.5), t)
    res = await asyncio.gather(
        *(r.structured(SafetyVerdict, "S", SCHEMA, MSGS, allow_hosted=False) for _ in range(3))
    )
    assert [x.provider for x in res] == ["local"] * 3 and not t.overlap


async def test_D_076_a_long_background_call_can_ask_for_more_local_time() -> None:
    r = Router(RouterConfig(LOCAL, local_timeout_s=0.1), SlowLocal(0.3))
    with pytest.raises(LLMError):
        await r.structured(SafetyVerdict, "S", SCHEMA, MSGS, allow_hosted=False)
    res = await r.structured(
        SafetyVerdict, "S", SCHEMA, MSGS, allow_hosted=False, local_timeout_s=1.0
    )
    assert res.provider == "local"


async def test_D_041_hosted_gpt_oss_gets_room_for_reasoning_tokens() -> None:
    from syncbud_core.llm.router import REASONING_ALLOWANCE

    oss = Provider("oss", "groq/openai/gpt-oss-120b", hosted=True, rpm=10, rpd=100)
    t = Scripted({"groq/openai/gpt-oss-120b": [OK], "groq/other": [OK]})
    r = Router(RouterConfig(local=LOCAL, hosted=(oss,)), t)
    await r.structured(SafetyVerdict, "compiler/SafetyVerdict.json", SCHEMA, MSGS, max_tokens=512)
    assert t.calls[-1].max_tokens == 512 + REASONING_ALLOWANCE
    other = Provider("other", "groq/other", hosted=True, rpm=10, rpd=100)
    r2 = Router(RouterConfig(local=LOCAL, hosted=(other,)), t)
    await r2.structured(SafetyVerdict, "compiler/SafetyVerdict.json", SCHEMA, MSGS, max_tokens=512)
    assert t.calls[-1].max_tokens == 512


async def test_D_041_transport_reads_endpoint_and_key_from_env_at_call_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import litellm
    from syncbud_core.llm.transport import LiteLLMTransport

    seen: dict[str, Any] = {}

    async def fake(**kw: Any) -> Any:
        seen.update(kw)

        class U:
            prompt_tokens = 1
            completion_tokens = 2

        class M:
            content = OK

        class C:
            message = M()

        class R:
            def __init__(self) -> None:
                self.choices = [C()]
                self.usage = U()

        return R()

    monkeypatch.setattr(litellm, "acompletion", fake)
    monkeypatch.setenv("CF_ACC", "acc123")
    monkeypatch.setenv("CF_KEY", "secret-value")
    (p,) = parse_hosted(
        "cf|openai/@cf/x|1|1|CF_KEY|reasoning_effort=low,api_key_env=CF_KEY,"
        "api_base=https://example.test/accounts/{CF_ACC}/ai/v1"
    )
    req = ChatRequest(
        model=p.model, messages=MSGS, schema_name="S", json_schema={}, extra=dict(p.params)
    )
    await LiteLLMTransport().complete(req)
    assert seen["api_base"] == "https://example.test/accounts/acc123/ai/v1"
    assert seen["api_key"] == "secret-value"
    assert seen["reasoning_effort"] == "low" and "api_key_env" not in seen
    assert "secret-value" not in repr(req)  # the request (and any cassette) never holds it


# ---- D-061: daily token / neuron limits -------------------------------------------------


def test_D_061_hosted_spec_carries_daily_units() -> None:
    groq, cf, plain = parse_hosted(
        "g|groq/x|10|100|K|reasoning_effort=low|200000;"
        "c|openai/y|300|100|K||10000@0.031818/0.068182;p|groq/z|10|100|K"
    )
    assert (groq.units_day, groq.unit_in, groq.unit_out) == (200000, 1.0, 1.0)
    assert dict(groq.params) == {"reasoning_effort": "low"}
    assert (cf.units_day, cf.unit_in, cf.unit_out) == (10000, 0.031818, 0.068182)
    assert plain.units_day is None
    chain = from_env({"GROQ_API_KEY": "k", "CLOUDFLARE_API_KEY": "k", "CLOUDFLARE_ACCOUNT_ID": "a"})
    assert all(p.units_day for p in chain.hosted)  # every default provider has a day limit


async def test_D_061_tokens_count_against_the_day_and_cut_off_at_80_percent() -> None:
    hosted = Provider("h", "groq/test", hosted=True, rpd=100, units_day=1000, unit_out=2.0)
    t = Scripted({"groq/test": [ChatReply(OK, 400, 200)], "ollama_chat/test": [OK]})
    r = Router(RouterConfig(local=LOCAL, hosted=(hosted,)), t)
    first = await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS)
    assert first.provider == "h"
    assert await r.usage.get(units_key("h")[0]) == 800  # 400 in + 200 out x 2
    second = await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS)
    assert second.provider == "local"  # 800 >= 80% of 1000 units: cut off for the day


async def test_D_061_daily_limit_429_marks_the_day_spent_without_waiting() -> None:
    sleeps: list[float] = []
    hosted = Provider("h", "groq/test", hosted=True, rpm=10, rpd=100, units_day=200000)
    day = RateLimitError("Rate limit reached on tokens per day (TPD): Limit 200000, Used 199000")
    t = Scripted({"groq/test": [day], "ollama_chat/test": [OK, OK]})
    r = Router(RouterConfig(local=LOCAL, hosted=(hosted,)), t)

    async def nap(s: float) -> None:
        sleeps.append(s)

    r._sleep = nap  # type: ignore[assignment]
    res = await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS, quota_wait_s=600)
    assert res.provider == "local" and "h:daily_limit" in res.attempts
    assert sleeps == []  # a daily limit is not worth a 20 s retry
    assert not await r.under_cutoff(hosted)
    again = await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS, quota_wait_s=600)
    assert again.provider == "local" and [c.model for c in t.calls].count("groq/test") == 1


async def test_D_061_minute_429_still_waits_and_retries() -> None:
    sleeps: list[float] = []
    minute = RateLimitError("Rate limit reached on tokens per minute (TPM): Limit 8000")
    t = Scripted({"groq/test": [minute, OK]})
    r = Router(RouterConfig(local=LOCAL, hosted=(HOSTED,)), t)

    async def nap(s: float) -> None:
        sleeps.append(s)

    r._sleep = nap  # type: ignore[assignment]
    res = await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS, quota_wait_s=600)
    assert res.provider == "hosted" and sleeps == [20.0]


class _Resp:
    def __init__(self, text: str) -> None:
        self.text = text
        self.headers: dict[str, str] = {}


async def test_D_061_cloudflare_daily_limit_is_read_from_the_body_and_waits_for_groq() -> None:
    """LiteLLM says only "Error code: 429"; Cloudflare's reason (4006) is in the body. With
    Groq's minute full, the call waits for Groq instead of failing over to local."""
    body = '{"errors":[{"message":"you have used up your daily free allocation of 10,000 neurons","code":4006}]}'
    cf_exc = RateLimitError("litellm.RateLimitError: OpenAIException - Error code: 429")
    cf_exc.response = _Resp(body)  # type: ignore[attr-defined]
    groq = Provider("g", "groq/test", hosted=True, rpm=10, rpd=100)
    cf = Provider("c", "openai/cf", hosted=True, rpm=300, rpd=100, units_day=10000)
    t = Scripted({"openai/cf": [cf_exc], "groq/test": [OK]})
    r = Router(RouterConfig(local=LOCAL, hosted=(groq, cf)), t)
    clock = [1_000_000.0]
    r._now = lambda: clock[0]

    async def nap(sec: float) -> None:
        clock[0] += sec

    r._sleep = nap  # type: ignore[assignment]
    minute, ttl = window_key("g", "minute", clock[0])
    await r.usage.incrby(minute, 8, ttl)  # Groq's minute is at its 80% cut-off
    res = await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS, quota_wait_s=120)
    assert res.provider == "g"
    assert not await r.under_cutoff(cf, clock[0])  # Cloudflare is spent for the day


async def test_D_109_a_shorter_question_and_no_repair_for_the_local_model_only() -> None:
    short = ({"type": "object", "title": "short"}, [{"role": "user", "content": "short"}])
    bad = json.dumps({"verdict": "maybe", "category": "none"})
    r, t = router({"groq/test": [bad, "{}"], "ollama_chat/test": [bad]})
    with pytest.raises(LLMError):
        await r.structured(
            SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS, local_repair=False, local_ask=short
        )
    assert [c.model for c in t.calls] == ["groq/test", "groq/test", "ollama_chat/test"]
    assert t.calls[0].messages[-1]["content"] == "x"  # the hosted request is unchanged
    assert t.calls[2].messages[-1]["content"] == "short"


async def test_D_109_a_tidied_local_reply_needs_no_second_call() -> None:
    wrapped = json.dumps({"properties": json.loads(OK)})

    def fix(d: Any) -> Any:
        return d.get("properties", d)

    r, t = router({"groq/test": [wrapped, OK], "ollama_chat/test": [wrapped]})
    local = await r.structured(
        SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS, allow_hosted=False, local_fix=fix
    )
    assert len(t.calls) == 1 and not local.repaired
    hosted = await r.structured(SafetyVerdict, "SafetyVerdict", SCHEMA, MSGS, local_fix=fix)
    assert hosted.provider == "hosted" and hosted.repaired  # hosted replies are never tidied


def test_D_109_the_log_never_holds_words_from_the_reply() -> None:
    reply = {"verdict": "allow", "category": "none", "My notes: patient Anna": 1}
    with pytest.raises(ValidationError) as exc:
        SafetyVerdict.model_validate(reply)
    assert _why(exc.value) == "extra_forbidden at ?"
