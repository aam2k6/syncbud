"""Transports send one chat request to one model and return the raw text reply.

`LiteLLMTransport` is the real one (LiteLLM SDK -> Ollama or a hosted provider). Tests and
`make eval-smoke` wrap it in a cassette (cassette.py) so no network is needed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class ChatRequest:
    model: str  # LiteLLM model string, e.g. "ollama_chat/qwen3:4b-instruct-2507-q4_K_M"
    messages: list[dict[str, str]]
    schema_name: str
    json_schema: dict[str, Any]
    temperature: float = 0.0
    seed: int | None = None
    max_tokens: int = 2048
    timeout_s: float = 60.0
    extra: dict[str, Any] = field(default_factory=dict)
    # "schema": the provider enforces json_schema as a grammar. "object": the provider only
    # enforces some JSON object; the schema is in the prompt (local models, D-019).
    json_mode: str = "schema"


@dataclass(frozen=True, slots=True)
class ChatReply:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    replayed: bool = False  # served from a cassette: no provider quota was used (D-039)


def strict_compatible(schema: Any) -> bool:
    """Strict structured outputs (OpenAI, Groq) need every object closed and every property
    required. Other schemas go best-effort; the router validates either way."""
    if isinstance(schema, dict):
        if schema.get("type") == "object" or "properties" in schema:
            if schema.get("additionalProperties") is not False:
                return False
            if set(schema.get("properties", {})) - set(schema.get("required", [])):
                return False
        return all(strict_compatible(v) for v in schema.values())
    if isinstance(schema, list):
        return all(strict_compatible(v) for v in schema)
    return True


class Transport(Protocol):
    async def complete(self, req: ChatRequest) -> ChatReply: ...


class LiteLLMTransport:
    """LiteLLM SDK. Imported lazily (about 170 MB): only processes that call an LLM pay."""

    def __init__(self, api_base: dict[str, str] | None = None) -> None:
        os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")  # no network on import
        self._api_base = api_base or {}

    async def complete(self, req: ChatRequest) -> ChatReply:
        import litellm

        litellm.telemetry = False
        provider = req.model.split("/", 1)[0]
        extra = dict(req.extra)
        # Per-provider endpoint and key (D-041). The spec names environment variables; the
        # secret is read here, at call time, and never stored in the request or a cassette.
        key_env = extra.pop("api_key_env", None)
        base = extra.pop("api_base", None)
        if base is not None:
            base = base.format_map(os.environ)
        resp: Any = await litellm.acompletion(
            model=req.model,
            messages=req.messages,
            temperature=req.temperature,
            seed=req.seed,
            max_tokens=req.max_tokens,
            timeout=req.timeout_s,
            num_retries=0,
            api_base=base or self._api_base.get(provider),
            **({"api_key": os.environ[key_env]} if key_env else {}),
            response_format={"type": "json_object"}
            if req.json_mode == "object"
            else {
                "type": "json_schema",
                "json_schema": {
                    "name": req.schema_name,
                    "schema": req.json_schema,
                    "strict": strict_compatible(req.json_schema),
                },
            },
            **extra,
        )
        usage = getattr(resp, "usage", None)
        return ChatReply(
            text=resp.choices[0].message.content or "",
            prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
            completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
        )
