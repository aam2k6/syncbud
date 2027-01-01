"""Structured LLM calls (SRS 10.x, NFR-REL-1, NFR-COST-1).

Every call names a JSON Schema and a Pydantic model. The reply is validated; one repair retry
sends the validation errors back. Hosted providers are tried first when allowed and under 80%
of their free limit, inside a shared time budget (8 s by default); then the local model, so a
hosted failure never blocks for more than 10 s. The LLM's output is data: callers validate it
further (graph checks, kernels) and never let it decide correctness.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import structlog
from pydantic import BaseModel, ValidationError

from .config import Provider, RouterConfig
from .transport import ChatRequest, Transport
from .usage import CUTOFF, MemoryUsageStore, UsageStore, units_key, window_key

REASONING_ALLOWANCE = 2048  # D-041: extra output tokens for gpt-oss reasoning on hosted calls

log = structlog.get_logger()


class LLMError(RuntimeError):
    """No provider produced a schema-valid reply."""


@dataclass(frozen=True, slots=True)
class StructuredResult[T: BaseModel]:
    value: T
    provider: str
    repaired: bool
    attempts: list[str] = field(default_factory=list)


def _repair_message(errors: str, echoed: bool = True) -> dict[str, str]:
    lead = "Your reply did not match" if echoed else "A previous reply to this did not match"
    return {
        "role": "user",
        "content": f"{lead} the JSON Schema. Errors:\n"
        + errors[:1500]
        + "\nReply again with only one JSON object that matches the schema.",
    }


def _why(exc: ValidationError | ValueError) -> str:
    """Kind and place of the first fault, for the log; never the reply's own text."""
    if not isinstance(exc, ValidationError):
        return "not json"
    e = exc.errors()[0]
    # an unexpected field is named by the model, maybe with words from a learner's notes
    loc = (*e["loc"][:-1], "?") if e["type"] == "extra_forbidden" else e["loc"]
    return f"{e['type']} at {'.'.join('*' if isinstance(x, int) else x for x in loc)}"[:120]


def _errors(exc: ValidationError | ValueError) -> str:
    if isinstance(exc, ValidationError):
        return "\n".join(f"- {'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:20])
    return f"- {exc}"


CHARS_PER_TOKEN = 3.0  # conservative estimate for English text and JSON
MIN_OUTPUT_TOKENS = 256
LOCAL_RESTART_S = 5.0  # Ollama reloads a killed runner in ~1-3 s (D-024)


GRAMMAR_DROP = frozenset({"pattern", "$schema", "$id"})
STRING_LENGTH = frozenset({"minLength", "maxLength"})


def grammar_schema(schema: Any) -> Any:
    """The schema sent to the model as its output grammar. `pattern` is dropped: Ollama's
    grammar compiler fails (HTTP 500) or crawls on our regexes, and hosted strict modes vary.
    String `minLength`/`maxLength` are dropped too: llama.cpp expands `{1,280}` into hundreds
    of grammar states and sampling slows to minutes per call. Array bounds stay (structure).
    Replies are still validated against the FULL schema afterwards (patterns and lengths
    included), and a violation gets the repair retry (D-017)."""
    if isinstance(schema, dict):
        is_string = schema.get("type") == "string"
        return {
            k: grammar_schema(v)
            for k, v in schema.items()
            if k not in GRAMMAR_DROP and not (is_string and k in STRING_LENGTH)
        }
    if isinstance(schema, list):
        return [grammar_schema(v) for v in schema]
    return schema


PROMPT_DROP = frozenset({"pattern", "$schema", "$id", "title"})
REPAIR_ECHO_MAX = 1200  # chars of a local reply worth echoing back in the repair turn


def prompt_schema(schema: Any) -> Any:
    """The schema as shown to the model in the prompt (JSON mode): keys in declared order,
    lengths kept as guidance, regexes left out (they are checked after the reply)."""
    if isinstance(schema, dict):
        return {k: prompt_schema(v) for k, v in schema.items() if k not in PROMPT_DROP}
    if isinstance(schema, list):
        return [prompt_schema(v) for v in schema]
    return schema


def with_schema(
    messages: list[dict[str, str]], json_schema: dict[str, Any]
) -> list[dict[str, str]]:
    """Append the schema to the system message for JSON-mode providers."""
    hint = (
        "\n\nOutput format: one JSON object that matches this JSON Schema, with the keys in "
        "the order shown and nothing else:\n"
        + json.dumps(
            # the root description is about the schema; models copied it in as a field
            {k: v for k, v in prompt_schema(json_schema).items() if k != "description"},
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
    out = [dict(m) for m in messages]
    for m in out:
        if m.get("role") == "system":
            m["content"] = m["content"] + hint
            return out
    return [{"role": "system", "content": hint.strip()}, *out]


def local_budget(
    ctx: int, messages: list[dict[str, str]], json_schema: dict[str, Any], wanted: int
) -> int:
    """Output tokens that still fit the local context after the prompt (and the schema, which
    Ollama turns into a grammar but some templates also echo)."""
    chars = sum(len(m.get("content", "")) for m in messages) + len(json.dumps(json_schema)) // 4
    prompt = int(chars / CHARS_PER_TOKEN) + 64
    return max(MIN_OUTPUT_TOKENS, min(wanted, ctx - prompt))


class Router:
    def __init__(
        self, config: RouterConfig, transport: Transport, usage: UsageStore | None = None
    ) -> None:
        self.config = config
        self.transport = transport
        self.usage = usage or MemoryUsageStore()
        self._now = time.time  # injectable for tests
        self._sleep = asyncio.sleep
        self._local_slots = asyncio.Semaphore(config.local_parallel)

    async def _run(self, p: Provider, timeout_s: float, *args: Any, repair: bool = True) -> Any:
        """One provider call under its timeout. Local calls first wait for a free slot of the
        runner, so time queued behind another call does not count against the timeout (D-031)."""
        call: Any = self._try  # (p, model, schema_name, json_schema, messages, seed, ...)
        if p.hosted:
            return await asyncio.wait_for(call(p, *args, timeout_s, repair), timeout=timeout_s)
        async with self._local_slots:
            return await asyncio.wait_for(call(p, *args, timeout_s, repair), timeout=timeout_s)

    async def _minute_bound(self) -> bool:
        """True when some hosted provider is blocked only by its minute window."""
        now = self._now()
        for p in self.config.hosted:
            if await self._day_ok(p, now) and p.rpm:
                return True
        return False

    async def _day_ok(self, p: Provider, now: float | None = None) -> bool:
        """Under 80% of the day's requests and of the day's units (tokens or neurons, D-061)."""
        if p.rpd:
            key, _ = window_key(p.name, "day", now)
            if await self.usage.get(key) >= int(p.rpd * CUTOFF):
                return False
        if p.units_day:
            key, _ = units_key(p.name, now)
            if await self.usage.get(key) >= int(p.units_day * CUTOFF):
                return False
        return True

    async def under_cutoff(self, p: Provider, now: float | None = None) -> bool:
        if p.rpm:
            key, _ = window_key(p.name, "minute", now)
            if await self.usage.get(key) >= int(p.rpm * CUTOFF):
                return False
        return await self._day_ok(p, now)

    async def _count_units(self, p: Provider, reply: Any) -> None:
        if not p.units_day:
            return
        used = math.ceil(reply.prompt_tokens * p.unit_in + reply.completion_tokens * p.unit_out)
        if used:
            key, ttl = units_key(p.name, self._now())
            await self.usage.incrby(key, used, ttl)

    async def _spent_for_today(self, p: Provider) -> None:
        """The provider refused a call for a daily limit (D-061): mark the day spent, so no
        call waits on it again until the next UTC day."""
        now = self._now()
        for (key, ttl), limit in (
            (units_key(p.name, now), p.units_day),
            (window_key(p.name, "day", now), p.rpd),
        ):
            if limit:
                left = limit - await self.usage.get(key)
                if left > 0:
                    await self.usage.incrby(key, left, ttl)
        log.warning("llm.daily_limit", provider=p.name)

    async def _count(self, p: Provider) -> None:
        for window in ("minute", "day"):
            key, ttl = window_key(p.name, window, self._now())
            await self.usage.incr(key, ttl)

    async def hosted_ready(self) -> bool:
        """Whether a hosted provider can serve now, or after its minute window. False means the
        next calls run on the local model."""
        for p in self.config.hosted:
            if await self.under_cutoff(p, self._now()):
                return True
        return await self._minute_bound()

    async def structured[T: BaseModel](
        self,
        model: type[T],
        schema_name: str,
        json_schema: dict[str, Any],
        messages: list[dict[str, str]],
        *,
        allow_hosted: bool = True,
        seed: int | None = None,
        temperature: float = 0.0,
        max_tokens: int = 2048,
        quota_wait_s: float = 0.0,
        hosted_budget_s: float | None = None,
        local_timeout_s: float | None = None,
        local_fix: Callable[[Any], Any] | None = None,
        allow_local: bool = True,
        repair: bool = True,
        local_repair: bool = True,
        local_ask: tuple[dict[str, Any], list[dict[str, str]]] | None = None,
    ) -> StructuredResult[T]:
        """`quota_wait_s` (background work such as compiles): wait up to this long for a hosted
        provider's minute window, or a short 429 retry-after, instead of falling back to the
        much slower local model. The learning loop leaves it at 0 (NFR-REL-1).
        `local_fix` may tidy a local reply's parsed JSON before validation (D-093); the result
        still has to pass the full schema. `allow_local=False`: raise LLMError
        instead of falling back, for a call too large for the local model.
        `repair=False`: no second try with the reply and its errors, for a call too large for that;
        `local_repair=False`: none for the local model only. `local_ask`: a shorter (schema,
        messages) for the local model; `local_fix` then fills in what was not asked (D-109)."""
        attempts: list[str] = []
        hosted: list[Provider] = []
        waited = 0.0
        if allow_hosted:
            hosted = [p for p in self.config.hosted if await self.under_cutoff(p, self._now())]
            while not hosted and waited < quota_wait_s and await self._minute_bound():
                pause = min(61.0 - self._now() % 60, quota_wait_s - waited)
                log.info("llm.quota_wait", seconds=round(pause, 1))
                await self._sleep(pause)
                waited += pause
                hosted = [p for p in self.config.hosted if await self.under_cutoff(p, self._now())]
        budget = self.config.hosted_budget_s if hosted_budget_s is None else hosted_budget_s
        start = time.monotonic()
        for p in [*hosted, *([self.config.local] if allow_local else [])]:
            if p.hosted:
                left = budget - (time.monotonic() - start)
                if left <= 0.05:
                    attempts.append(f"{p.name}:skipped(budget)")
                    continue
            else:  # a long background call may ask for more (D-076)
                left = local_timeout_s or self.config.local_timeout_s
                repair = repair and local_repair
                if local_ask is not None:
                    json_schema, messages = local_ask
            try:
                result = await self._run(
                    p,
                    left,
                    model,
                    schema_name,
                    json_schema,
                    messages,
                    seed,
                    temperature,
                    max_tokens,
                    local_fix,
                    repair=repair,
                )
            except TimeoutError:
                attempts.append(f"{p.name}:timeout")
                log.warning("llm.timeout", provider=p.name, schema=schema_name)
                continue
            except Exception as exc:
                if p.hosted and _daily_limit(exc):
                    await self._spent_for_today(p)
                    attempts.append(f"{p.name}:daily_limit")
                    if waited < quota_wait_s and await self._minute_bound():
                        # Another provider is only waiting for its minute window: start over
                        # with this one marked spent instead of falling through to local.
                        return await self.structured(
                            model,
                            schema_name,
                            json_schema,
                            messages,
                            allow_hosted=allow_hosted,
                            seed=seed,
                            temperature=temperature,
                            max_tokens=max_tokens,
                            quota_wait_s=quota_wait_s - waited,
                            hosted_budget_s=hosted_budget_s,
                            local_fix=local_fix,
                            allow_local=allow_local,
                            repair=repair,
                            local_timeout_s=local_timeout_s,
                            local_repair=local_repair,
                            local_ask=local_ask,
                        )
                    continue
                retry_after = _retry_after(exc) if p.hosted else None
                if retry_after is not None and waited + retry_after <= quota_wait_s:
                    log.info("llm.rate_limited", provider=p.name, retry_after=retry_after)
                    await self._sleep(retry_after)
                    waited += retry_after
                    start = time.monotonic()
                    try:
                        result = await self._run(
                            p,
                            budget,
                            model,
                            schema_name,
                            json_schema,
                            messages,
                            seed,
                            temperature,
                            max_tokens,
                            local_fix,
                            repair=repair,
                        )
                    except Exception as again:
                        exc = again
                    else:
                        if result is not None:
                            value, repaired = result
                            attempts.append(f"{p.name}:ok(after 429)")
                            log.info(
                                "llm.ok", provider=p.name, schema=schema_name, repaired=repaired
                            )
                            return StructuredResult(value, p.name, repaired, attempts)
                        attempts.append(f"{p.name}:invalid")
                        continue
                if not p.hosted and _transient(exc):
                    # The local runner died (seen: llama-server OOM-killed, D-024) and Ollama
                    # reloads it in seconds: retry once instead of failing the whole compile.
                    log.warning("llm.local_restart", schema=schema_name, error=type(exc).__name__)
                    await self._sleep(LOCAL_RESTART_S)
                    try:
                        result = await self._run(
                            p,
                            left,
                            model,
                            schema_name,
                            json_schema,
                            messages,
                            seed,
                            temperature,
                            max_tokens,
                            local_fix,
                            repair=repair,
                        )
                    except Exception as again:
                        exc = again
                    else:
                        if result is not None:
                            value, repaired = result
                            attempts.append(f"{p.name}:ok(after restart)")
                            log.info(
                                "llm.ok", provider=p.name, schema=schema_name, repaired=repaired
                            )
                            return StructuredResult(value, p.name, repaired, attempts)
                        attempts.append(f"{p.name}:invalid")
                        continue
                attempts.append(f"{p.name}:error({type(exc).__name__})")
                log.warning(
                    "llm.error", provider=p.name, schema=schema_name, error=type(exc).__name__
                )
                continue
            if result is None:
                attempts.append(f"{p.name}:invalid")
                continue
            value, repaired = result
            attempts.append(f"{p.name}:ok")
            log.info("llm.ok", provider=p.name, schema=schema_name, repaired=repaired)
            return StructuredResult(value, p.name, repaired, attempts)
        raise LLMError(f"no valid reply for {schema_name}: {', '.join(attempts)}")

    async def _try[T: BaseModel](
        self,
        p: Provider,
        model: type[T],
        schema_name: str,
        json_schema: dict[str, Any],
        messages: list[dict[str, str]],
        seed: int | None,
        temperature: float,
        max_tokens: int,
        local_fix: Callable[[Any], Any] | None,
        timeout_s: float,
        repair: bool = True,
    ) -> tuple[T, bool] | None:
        first_mode = "object" if not p.hosted and self.config.local_format == "object" else "schema"
        msgs = with_schema(messages, json_schema) if first_mode == "object" else list(messages)
        grammar = grammar_schema(json_schema)
        for attempt in range(2 if repair else 1):  # first try + one repair retry
            # The repair retry always uses the grammar: it enforces enums and structure, and
            # the model's first answer is already in context, so key order matters less (D-019).
            json_mode = first_mode if attempt == 0 else "schema"
            limit = max_tokens
            if p.hosted and "gpt-oss" in p.model:
                # D-041: reasoning tokens count against max_tokens; without room for them
                # Cloudflare replies stopped at the cap as truncated JSON.
                limit = max_tokens + REASONING_ALLOWANCE
            extra: dict[str, Any] = dict(p.params)
            if not p.hosted:
                limit = local_budget(self.config.local_ctx, msgs, json_schema, max_tokens)
                if p.model.startswith("ollama"):
                    extra["num_ctx"] = self.config.local_ctx
            req = ChatRequest(
                model=p.model,
                messages=msgs,
                schema_name=schema_name,
                json_schema=grammar,
                temperature=temperature,
                seed=seed,
                max_tokens=limit,
                timeout_s=timeout_s,
                extra=extra,
                json_mode=json_mode,
            )
            try:
                reply = await self.transport.complete(req)
            except Exception as exc:
                # A request the provider refused for its rate limit was not served: counting it
                # would cut the provider off for the day after a run of 429s (D-030).
                if p.hosted and _retry_after(exc) is None and not _no_network(exc):
                    await self._count(p)
                raise
            if p.hosted and not reply.replayed:  # a cassette replay used no quota
                await self._count(p)
                await self._count_units(p, reply)
            try:
                parsed = _parse_json(reply.text)
                if local_fix is not None and not p.hosted:
                    parsed = local_fix(parsed)
                return model.model_validate(parsed), attempt == 1
            except (ValidationError, ValueError) as exc:
                log.info(
                    "llm.invalid",
                    provider=p.name,
                    schema=schema_name,
                    attempt=attempt,
                    why=_why(exc),
                )
                if p.hosted or len(reply.text) <= REPAIR_ECHO_MAX:
                    msgs = [
                        *msgs,
                        {"role": "assistant", "content": reply.text[:4000]},
                        _repair_message(_errors(exc)),
                    ]
                else:
                    # A long local reply plus the schema would leave no room in the context
                    # (seen: repairs cut off at 256 tokens). Ask afresh under the grammar.
                    msgs = [*messages, _repair_message(_errors(exc), echoed=False)]
        return None


def _transient(exc: BaseException) -> bool:
    """A server-side failure worth one retry: HTTP 5xx or a dropped connection."""
    if isinstance(exc, TimeoutError):
        return False
    status = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None
    )
    if isinstance(status, int):
        return 500 <= status < 600
    return type(exc).__name__ in {
        "InternalServerError",
        "ServiceUnavailableError",
        "APIConnectionError",
        "ConnectError",
        "RemoteProtocolError",
    }


def _no_network(exc: BaseException) -> bool:
    """A cassette miss in replay never reached the provider, so it used no quota (D-039)."""
    return type(exc).__name__ == "CassetteMissError"


def _daily_limit(exc: BaseException) -> bool:
    """A 429 for the day's quota, not the minute's: Groq names the window ("tokens per day
    (TPD)", "requests per day (RPD)"); Cloudflare says the daily free allocation is used (4006).
    Waiting 20 s and retrying cannot help (D-061)."""
    if _retry_after(exc) is None:
        return False
    # LiteLLM's message is only "Error code: 429": the provider's words are in the body.
    resp = getattr(exc, "response", None)
    parts = (str(exc), str(getattr(exc, "body", "") or ""), str(getattr(resp, "text", "") or ""))
    text = " ".join(parts).lower()
    return any(m in text for m in ("per day", "(tpd)", "(rpd)", "daily", "4006"))


def _retry_after(exc: BaseException) -> float | None:
    """Seconds to wait for a provider's 429, or None if this is not a rate limit."""
    status = getattr(exc, "status_code", None) or getattr(
        getattr(exc, "response", None), "status_code", None
    )
    if status != 429 and type(exc).__name__ != "RateLimitError":
        return None
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    try:
        return max(1.0, min(float(headers.get("retry-after", 20)), 60.0))
    except (TypeError, ValueError):
        return 20.0


def _parse_json(text: str) -> Any:
    """Parse a JSON object; tolerate a ```json fence some models add."""
    s = text.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else ""
        s = s.rsplit("```", 1)[0]
    try:
        return json.loads(s)
    except json.JSONDecodeError as exc:
        raise ValueError(f"not valid JSON ({exc.msg} at {exc.pos})") from exc
