"""Client for the kernel runner (`POST /run`, cluster-internal)."""

from __future__ import annotations

from typing import Any, Protocol

import httpx


class KernelClient(Protocol):
    async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]: ...


class KernelCallError(RuntimeError):
    pass


class HttpKernelClient:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=httpx.Timeout(30.0), transport=transport
        )

    async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
        r = await self._http.post("/run", json={"kernel": kernel, "op": op, "payload": payload})
        if r.status_code == 422:
            raise KernelCallError(str(r.json().get("detail", "rejected"))[:300])
        r.raise_for_status()
        out: dict[str, Any] = r.json()
        return out

    async def aclose(self) -> None:
        await self._http.aclose()
