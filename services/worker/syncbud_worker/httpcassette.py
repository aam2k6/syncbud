"""An HTTP cassette for a worker's client when SYNCBUD_HTTP_CASSETTE is set (e2e, D-004).

Both worker roles use it: retrieval (Wikipedia grounding) and compile (the profiler's
Wikidata and Wikipedia calls, D-072). Each role gets its own file, so two processes never
write the same cassette.
"""

from __future__ import annotations

import os
import pathlib
from typing import Any

from syncbud_core.llm.cassette import Cassette, CassetteHTTPTransport


def http_transport() -> Any:
    path = os.environ.get("SYNCBUD_HTTP_CASSETTE")
    if not path:
        return None
    mode = os.environ.get("SYNCBUD_HTTP_CASSETTE_MODE", "replay")
    import httpx

    inner = None if mode == "replay" else httpx.AsyncHTTPTransport()
    return CassetteHTTPTransport(Cassette(pathlib.Path(path), mode), inner)  # type: ignore[arg-type]
