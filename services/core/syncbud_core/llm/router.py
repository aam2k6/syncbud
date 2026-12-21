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
import time
from dataclasses import dataclass, field
from typing import Any

import structlog
from pydantic import BaseModel, ValidationError

from .config import Provider, RouterConfig
from .transport import ChatRequest, Transport
from .usage import CUTOFF, MemoryUsageStore, UsageStore, window_key

log = structlog.get_logger()


class LLMError(RuntimeError):
    """No provider produced a schema-valid reply."""


@dataclass(frozen=True, slots=True)
class StructuredResult[T: BaseModel]:
    value: T
    provider: str
    repaired: bool
    attempts: list[str] = field(default_factory=list)


def _repair_message(errors: str) -> dict[str, str]:
    return {
        "role": "user",
        "content": "Your reply did not match the JSON Schema. Errors:\n"
        + errors[:1500]
        + "\nReply again with only one JSON object that matches the schema.",
    }


def _errors(exc: ValidationError | ValueError) -> str:
    if isinstance(exc, ValidationError):
        return "\n".join(f"- {'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:20])
    return f"- {exc}"


CHARS_PER_TOKEN = 3.0  # conservative estimate for English text and JSON
MIN_OUTPUT_TOKENS = 256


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

    async def under_cutoff(self, p: Provider, now: float | None = None) -> bool:
        for window, limit in (("minute", p.rpm), ("day", p.rpd)):
            if limit:
                key, _ = window_key(p.name, window, now)
                if await self.usage.get(key) >= int(limit * CUTOFF):
                    return False
        return True

    async def _count(self, p: Provider) -> None:
        for window in ("minute", "day"):
            key, ttl = window_key(p.name, window)
            await self.usage.incr(key, ttl)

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
    ) -> StructuredResult[T]:
        attempts: list[str] = []
        hosted: list[Provider] = []
        if allow_hosted:
            hosted = [p for p in self.config.hosted if await self.under_cutoff(p)]
        start = time.monotonic()
        for p in [*hosted, self.config.local]:
            if p.hosted:
                left = self.config.hosted_budget_s - (time.monotonic() - start)
                if left <= 0.05:
                    attempts.append(f"{p.name}:skipped(budget)")
                    continue
            else:
                left = self.config.local_timeout_s
            try:
                result = await asyncio.wait_for(
                    self._try(
                        p,
                        model,
                        schema_name,
                        json_schema,
                        messages,
                        seed,
                        temperature,
                        max_tokens,
                        left,
                    ),
                    timeout=left,
                )
            except TimeoutError:
                attempts.append(f"{p.name}:timeout")
                log.warning("llm.timeout", provider=p.name, schema=schema_name)
                continue
            except Exception as exc:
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
        timeout_s: float,
    ) -> tuple[T, bool] | None:
        msgs = list(messages)
        grammar = grammar_schema(json_schema)
        for attempt in range(2):  # first try + one repair retry
            limit, extra = max_tokens, {}
            if not p.hosted:
                limit = local_budget(self.config.local_ctx, msgs, json_schema, max_tokens)
                if p.model.startswith("ollama"):
                    extra = {"num_ctx": self.config.local_ctx}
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
            )
            if p.hosted:
                await self._count(p)
            reply = await self.transport.complete(req)
            try:
                return model.model_validate(_parse_json(reply.text)), attempt == 1
            except (ValidationError, ValueError) as exc:
                log.info("llm.invalid", provider=p.name, schema=schema_name, attempt=attempt)
                msgs = [
                    *msgs,
                    {"role": "assistant", "content": reply.text[:4000]},
                    _repair_message(_errors(exc)),
                ]
        return None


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
