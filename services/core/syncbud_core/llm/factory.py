"""Build the router's transport from the environment (cassettes for CI and evals, D-004)."""

from __future__ import annotations

import os
import pathlib

from .cassette import Cassette, CassetteTransport, Mode
from .config import RouterConfig
from .transport import LiteLLMTransport, Transport


def transport_from_env(config: RouterConfig, env: dict[str, str] | None = None) -> Transport:
    e = env if env is not None else dict(os.environ)
    live: Transport = LiteLLMTransport(config.api_base)
    path = e.get("SYNCBUD_LLM_CASSETTE")
    if not path:
        return live
    mode: Mode = e.get("SYNCBUD_LLM_CASSETTE_MODE", "replay")  # type: ignore[assignment]
    return CassetteTransport(None if mode == "replay" else live, Cassette(pathlib.Path(path), mode))
