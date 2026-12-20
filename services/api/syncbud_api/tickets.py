"""Short-lived, single-use SSE stream tickets (FR-ONB-2, SRS 10.1).

EventSource cannot send an Authorization header, so the browser first trades its
bearer token for a ticket and puts the ticket in the stream URL. A ticket lives
60 s and is deleted atomically when used (GETDEL), so it cannot be replayed.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Protocol

PREFIX = "stream-ticket:"


class TicketStore(Protocol):
    async def set(self, name: str, value: str, *, ex: int, nx: bool) -> bool | None: ...
    async def getdel(self, name: str) -> bytes | str | None: ...
    async def ping(self) -> bool: ...


async def issue_ticket(store: TicketStore, user_id: uuid.UUID, ttl_s: int) -> tuple[str, datetime]:
    ticket = "tkt_" + secrets.token_urlsafe(32)
    stored = await store.set(PREFIX + ticket, str(user_id), ex=ttl_s, nx=True)
    if not stored:  # pragma: no cover - 256-bit collision
        raise RuntimeError("ticket collision")
    return ticket, datetime.now(UTC) + timedelta(seconds=ttl_s)


async def redeem_ticket(store: TicketStore, ticket: str) -> uuid.UUID | None:
    if not ticket.startswith("tkt_") or len(ticket) > 100:
        return None
    raw = await store.getdel(PREFIX + ticket)
    if raw is None:
        return None
    value = raw.decode() if isinstance(raw, bytes) else raw
    try:
        return uuid.UUID(value)
    except ValueError:
        return None
