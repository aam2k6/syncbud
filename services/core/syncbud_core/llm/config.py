"""Router configuration from environment variables. No secrets live here: hosted providers'
API keys are read by LiteLLM from their standard variables (for example GROQ_API_KEY), and a
hosted provider is only used when its key variable is set."""

from __future__ import annotations

import os
from collections.abc import MutableMapping
from dataclasses import dataclass

DEFAULT_LOCAL_MODEL = "ollama_chat/qwen3:4b-instruct-2507-q4_K_M"  # ADR-002

# Free hosted tiers tried in order before the local model (ADR-002, "More hosted capacity").
# Each is used only when all of its key variables are set. Limits are the providers' published
# free-tier limits; the router stops at 80% of them. Cloudflare's free allocation is 10,000
# neurons a day per account, not a request count: about 40 compile calls of gpt-oss-120b at
# ~250 neurons each (ADR-002), so it is expressed as 40 requests a day. LiteLLM rejects
# `reasoning_effort` for Cloudflare, so it runs at the model's default (medium).
DEFAULT_HOSTED = ";".join(
    (
        # D-061: Groq's free tier also caps tokens per day (200K TPD for gpt-oss-120b), which a
        # day of judge batches spends long before 100 requests; Cloudflare's 10K free neurons
        # are 31,818 per M input and 68,182 per M output tokens (pricing page, 2026-12-24).
        "groq-oss120|groq/openai/gpt-oss-120b|10|100|GROQ_API_KEY|reasoning_effort=low|200000",
        # D-038: the same model on a second provider comes before any weaker model
        # D-039: ~91 neurons a call (Cloudflare's billed tokens on 2026-12-23: 409 in + 1145 out
        # incl. reasoning); 100/day with the 80% cut-off is ~7.3K of the 10K free neurons
        # D-041: Cloudflare's OpenAI-compatible endpoint, so reasoning_effort reaches the model
        # (LiteLLM's native `cloudflare/` provider rejects it and the model ran at medium).
        "cf-oss120|openai/@cf/openai/gpt-oss-120b|300|100|CLOUDFLARE_API_KEY+CLOUDFLARE_ACCOUNT_ID"
        "|reasoning_effort=low,api_key_env=CLOUDFLARE_API_KEY,"
        "api_base=https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/v1"
        "|10000@0.031818/0.068182",
        "groq-qwen|groq/qwen/qwen3.8-27b|10|100|GROQ_API_KEY||200000",
        "groq-oss20|groq/openai/gpt-oss-20b|10|100|GROQ_API_KEY|reasoning_effort=low|200000",
    )
)

# Cloudflare calls its credential an "API token"; LiteLLM reads CLOUDFLARE_API_KEY (D-038).
KEY_ALIASES = {"CLOUDFLARE_API_KEY": "CLOUDFLARE_API_TOKEN"}


def apply_key_aliases(env: MutableMapping[str, str]) -> None:
    """Fill each LiteLLM key variable from its alias when only the alias is set."""
    for key, alias in KEY_ALIASES.items():
        if not env.get(key) and env.get(alias):
            env[key] = env[alias]


@dataclass(frozen=True, slots=True)
class Provider:
    name: str
    model: str
    hosted: bool
    rpm: int | None = None  # known free-tier requests per minute
    rpd: int | None = None  # known free-tier requests per day
    key_env: str | None = None
    params: tuple[tuple[str, str], ...] = ()  # extra request params, e.g. reasoning_effort=low
    # D-061: the free daily limit in the provider's own units, with units per input and per
    # output token: Groq counts tokens (TPD, 1 and 1), Cloudflare counts neurons per token.
    units_day: int | None = None
    unit_in: float = 1.0
    unit_out: float = 1.0


@dataclass(frozen=True, slots=True)
class RouterConfig:
    local: Provider
    hosted: tuple[Provider, ...] = ()
    hosted_budget_s: float = 8.0  # NFR-REL-1: fall back to local within 10 s
    local_timeout_s: float = 180.0  # CPU-only 4B model; compile jobs are background work
    # Calls the local runner serves at once (OLLAMA_NUM_PARALLEL). More are queued in the router,
    # so a call's timeout starts when it is served, not while it waits (D-031).
    local_parallel: int = 1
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
    """`name|litellm-model|rpm|rpd|KEY_ENV|k=v,k=v|UNITS;...`, for example
    `groq-oss|groq/openai/gpt-oss-120b|10|100|GROQ_API_KEY|reasoning_effort=low|200000`.
    UNITS (D-061) is the daily limit in the provider's units, optionally with units per input
    and output token: `10000@0.031818/0.068182` (Cloudflare neurons); plain is 1 per token.
    Providers are tried in order; a provider is skipped unless every variable in KEY_ENV
    (joined with `+`, e.g. `CLOUDFLARE_API_KEY+CLOUDFLARE_ACCOUNT_ID`) is set."""
    out = []
    for part in filter(None, (p.strip() for p in spec.split(";"))):
        name, model, rpm, rpd, key_env, extra, units = [*part.split("|"), *[""] * 6][:7]
        limit, _, weights = units.partition("@")
        w_in, _, w_out = weights.partition("/")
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
                int(limit) if limit else None,
                float(w_in) if w_in else 1.0,
                float(w_out) if w_out else 1.0,
            )
        )
    return tuple(out)


def from_env(env: dict[str, str] | None = None) -> RouterConfig:
    if env is None:  # LiteLLM reads the key from the process environment
        apply_key_aliases(os.environ)
    e = dict(env) if env is not None else dict(os.environ)
    apply_key_aliases(e)
    spec = e.get("SYNCBUD_LLM_HOSTED", "").strip() or DEFAULT_HOSTED
    if spec.lower() == "none":
        spec = ""
    hosted = tuple(
        p
        for p in parse_hosted(spec)
        if not p.key_env or all(e.get(k) for k in p.key_env.split("+"))
    )
    return RouterConfig(
        local=Provider(
            "local", e.get("SYNCBUD_LLM_LOCAL_MODEL", DEFAULT_LOCAL_MODEL), hosted=False
        ),
        hosted=hosted,
        hosted_budget_s=float(e.get("SYNCBUD_LLM_HOSTED_BUDGET_S", "8")),
        local_timeout_s=float(e.get("SYNCBUD_LLM_LOCAL_TIMEOUT_S", "180")),
        local_parallel=max(1, int(e.get("OLLAMA_NUM_PARALLEL", "1"))),
        ollama_url=e.get("OLLAMA_URL", "http://ollama:11434"),
        local_ctx=int(e.get("SYNCBUD_LLM_LOCAL_CTX", "4096")),
        local_format=e.get("SYNCBUD_LLM_LOCAL_FORMAT", "object")
        if e.get("SYNCBUD_LLM_LOCAL_FORMAT", "object") in ("object", "schema")
        else "object",
    )
