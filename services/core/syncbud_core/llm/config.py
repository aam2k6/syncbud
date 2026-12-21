"""Router configuration from environment variables. No secrets live here: hosted providers'
API keys are read by LiteLLM from their standard variables (for example GROQ_API_KEY), and a
hosted provider is only used when its key variable is set."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_LOCAL_MODEL = "ollama_chat/qwen3:4b-instruct-2507-q4_K_M"  # ADR-002


@dataclass(frozen=True, slots=True)
class Provider:
    name: str
    model: str
    hosted: bool
    rpm: int | None = None  # known free-tier requests per minute
    rpd: int | None = None  # known free-tier requests per day
    key_env: str | None = None
    params: tuple[tuple[str, str], ...] = ()  # extra request params, e.g. reasoning_effort=low


@dataclass(frozen=True, slots=True)
class RouterConfig:
    local: Provider
    hosted: tuple[Provider, ...] = ()
    hosted_budget_s: float = 8.0  # NFR-REL-1: fall back to local within 10 s
    local_timeout_s: float = 180.0  # CPU-only 4B model; compile jobs are background work
    ollama_url: str = "http://ollama:11434"
    # Context window for the local model, fixed so CPU and GPU behave the same and memory stays
    # bounded (KV cache). Prompt + output are clamped to fit it (a 4B model that runs past its
    # context shifts and degenerates into repetition).
    local_ctx: int = 4096
    # How the local model is held to the schema (D-019). "object": Ollama's JSON mode plus the
    # schema in the prompt; "schema": the schema as a grammar. llama.cpp's grammar writes keys
    # in alphabetical order, which made the model answer before the question (D-019).
    local_format: str = "object"

    @property
    def api_base(self) -> dict[str, str]:
        return {"ollama_chat": self.ollama_url, "ollama": self.ollama_url}


def parse_hosted(spec: str) -> tuple[Provider, ...]:
    """`name|litellm-model|rpm|rpd|KEY_ENV|k=v,k=v;...`, for example
    `groq-oss|groq/openai/gpt-oss-120b|10|100|GROQ_API_KEY|reasoning_effort=low`.
    Providers are tried in order; a provider whose key variable is unset is skipped."""
    out = []
    for part in filter(None, (p.strip() for p in spec.split(";"))):
        name, model, rpm, rpd, key_env, extra = [*part.split("|"), "", "", "", "", ""][:6]
        params = tuple(
            (k.strip(), v.strip())
            for k, _, v in (kv.partition("=") for kv in extra.split(",") if "=" in kv)
        )
        out.append(
            Provider(
                name,
                model,
                True,
                int(rpm) if rpm else None,
                int(rpd) if rpd else None,
                key_env or None,
                params,
            )
        )
    return tuple(out)


def from_env(env: dict[str, str] | None = None) -> RouterConfig:
    e = env if env is not None else dict(os.environ)
    hosted = tuple(
        p
        for p in parse_hosted(e.get("SYNCBUD_LLM_HOSTED", ""))
        if not p.key_env or e.get(p.key_env)
    )
    return RouterConfig(
        local=Provider(
            "local", e.get("SYNCBUD_LLM_LOCAL_MODEL", DEFAULT_LOCAL_MODEL), hosted=False
        ),
        hosted=hosted,
        hosted_budget_s=float(e.get("SYNCBUD_LLM_HOSTED_BUDGET_S", "8")),
        local_timeout_s=float(e.get("SYNCBUD_LLM_LOCAL_TIMEOUT_S", "180")),
        ollama_url=e.get("OLLAMA_URL", "http://ollama:11434"),
        local_ctx=int(e.get("SYNCBUD_LLM_LOCAL_CTX", "4096")),
        local_format=e.get("SYNCBUD_LLM_LOCAL_FORMAT", "object")
        if e.get("SYNCBUD_LLM_LOCAL_FORMAT", "object") in ("object", "schema")
        else "object",
    )
