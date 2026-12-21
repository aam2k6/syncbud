"""The session's SSE stream of AG-UI events (FR-UI-1, SRS 10.1).

M0 skeleton: after redeeming the ticket it sends one CUSTOM ``syncbud.stream_ready``
event, then keeps the connection open with SSE comment heartbeats. Later
milestones publish A2UI activity events and ``hobby_status`` events here.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from ag_ui.core import CustomEvent
from fastapi import APIRouter, HTTPException, Query, Request, status
from sse_starlette import EventSourceResponse, ServerSentEvent

from syncbud_api.tickets import redeem_ticket

router = APIRouter(prefix="/v1", tags=["stream"])

HEARTBEAT_S = 15


@router.get("/stream")
async def stream(
    request: Request, ticket: str = Query(min_length=1, max_length=100)
) -> EventSourceResponse:
    user_id = await redeem_ticket(request.app.state.redis, ticket)
    if user_id is None or await request.app.state.users.get(user_id) is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired stream ticket")

    async def events() -> AsyncIterator[ServerSentEvent]:
        ready = CustomEvent(name="syncbud.stream_ready", value={"user_id": str(user_id)})
        yield ServerSentEvent(data=ready.model_dump_json(by_alias=True, exclude_none=True))
        while not await request.is_disconnected():
            await asyncio.sleep(1)
            if request.app.state.stream_once:
                return

    return EventSourceResponse(events(), ping=HEARTBEAT_S)
