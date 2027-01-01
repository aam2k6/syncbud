"""Client for the kernel runner (`POST /run`, cluster-internal)."""

from __future__ import annotations

from typing import Any, Protocol

import httpx


class KernelClient(Protocol):
    async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]: ...


class KernelCallError(RuntimeError):
    """The kernel refused the request (bad payload, code that does not run)."""


class KernelUnavailableError(KernelCallError):
    """The kernel runner could not be reached or broke: worth trying again (D-102)."""


class UnreadableAnswerError(KernelCallError):
    """The learner's text is not a number or value; the message is safe to show (D-103)."""


class HttpKernelClient:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = httpx.AsyncClient(
            base_url=base_url, timeout=httpx.Timeout(30.0), transport=transport
        )

    async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            r = await self._http.post("/run", json={"kernel": kernel, "op": op, "payload": payload})
            if r.status_code == 422:
                raise KernelCallError(str(r.json().get("detail", "rejected"))[:300])
            if r.status_code == 400:
                raise UnreadableAnswerError(str(r.json().get("detail", ""))[:280])
            r.raise_for_status()
        except httpx.HTTPError as exc:  # not an OSError: callers would answer HTTP 500
            raise KernelUnavailableError(type(exc).__name__) from exc
        out: dict[str, Any] = r.json()
        return out

    async def aclose(self) -> None:
        await self._http.aclose()
