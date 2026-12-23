"""Record/replay for LLM and HTTP calls (D-004).

A cassette is a JSON file mapping a stable key to a recorded reply. Keys hash everything that
affects the reply (model, messages, schema, temperature, seed), so a changed prompt is a
cassette miss, never a silently stale answer. Modes: "replay" (miss = error, used in CI),
"record" (call through and save), "auto" (replay, record misses; local only).
"""

from __future__ import annotations

import hashlib
import json
import pathlib
from collections.abc import Callable
from typing import Any, Literal

import httpx

from .transport import ChatReply, ChatRequest, Transport

Mode = Literal["replay", "record", "auto"]


class CassetteMissError(LookupError):
    pass


def _key(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[
        :32
    ]


class Cassette:
    def __init__(self, path: pathlib.Path, mode: Mode = "replay") -> None:
        self.path = path
        self.mode = mode
        self._data: dict[str, Any] = json.loads(path.read_text()) if path.exists() else {}
        self._dirty = False

    def get(self, key: str) -> Any | None:
        return self._data.get(key)

    def put(self, key: str, value: Any) -> None:
        self._data[key] = value
        self._dirty = True

    def save(self) -> None:
        if self._dirty:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(self._data, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
            )
            self._dirty = False


def chat_key(req: ChatRequest) -> str:
    key: dict[str, object] = {
        "model": req.model,
        "messages": req.messages,
        "schema": req.schema_name,
        "json_schema": req.json_schema,
        "temperature": req.temperature,
        "seed": req.seed,
    }
    if req.json_mode != "schema":
        key["json_mode"] = req.json_mode
    return _key(key)


class CassetteTransport:
    def __init__(self, inner: Transport | None, cassette: Cassette) -> None:
        self.inner = inner
        self.cassette = cassette

    async def complete(self, req: ChatRequest) -> ChatReply:
        key = chat_key(req)
        hit = self.cassette.get(key)
        if hit is not None and self.cassette.mode != "record":
            return ChatReply(
                hit["text"],
                hit.get("prompt_tokens", 0),
                hit.get("completion_tokens", 0),
                replayed=True,
            )
        if self.cassette.mode == "replay" or self.inner is None:
            raise CassetteMissError(f"no recorded reply for {req.schema_name} ({key})")
        reply = await self.inner.complete(req)
        self.cassette.put(
            key,
            {
                "schema": req.schema_name,
                "model": req.model,
                "text": reply.text,
                "prompt_tokens": reply.prompt_tokens,
                "completion_tokens": reply.completion_tokens,
            },
        )
        self.cassette.save()
        return reply


class CassetteHTTPTransport(httpx.AsyncBaseTransport):
    """httpx transport for Wikipedia and other HTTP sources. Only GET is recorded."""

    def __init__(
        self,
        cassette: Cassette,
        inner: httpx.AsyncBaseTransport | None = None,
        keep: Callable[[int, str], bool] | None = None,
    ) -> None:
        self.cassette = cassette
        self.inner = inner
        self.keep = keep  # which replies to record; an API's "busy" error must not be replayed

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        key = _key({"method": request.method, "url": str(request.url)})
        hit = self.cassette.get(key)
        if hit is not None and self.cassette.mode != "record":
            return httpx.Response(
                hit["status"], headers=hit["headers"], content=hit["body"].encode(), request=request
            )
        if self.cassette.mode == "replay" or self.inner is None:
            raise CassetteMissError(f"no recorded response for {request.method} {request.url}")
        resp = await self.inner.handle_async_request(request)
        body = (await resp.aread()).decode("utf-8", "replace")
        headers = {"content-type": resp.headers.get("content-type", "application/json")}
        if self.keep is None or self.keep(resp.status_code, body):
            self.cassette.put(
                key,
                {
                    "url": str(request.url),
                    "status": resp.status_code,
                    "headers": headers,
                    "body": body,
                },
            )
            self.cassette.save()
        return httpx.Response(
            resp.status_code, headers=headers, content=body.encode(), request=request
        )
