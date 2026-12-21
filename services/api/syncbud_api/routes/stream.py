"""The session's SSE stream of AG-UI events (FR-UI-1, SRS 10.1).

After redeeming the ticket it sends one CUSTOM ``syncbud.stream_ready`` event, then
forwards the user's live events (for example ``syncbud.compile_progress``) that workers
publish on Redis (D-006), with SSE comment heartbeats in between.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from ag_ui.core import CustomEvent
from fastapi import APIRouter, HTTPException, Query, Request, status
from sse_starlette import EventSourceResponse, ServerSentEvent
from syncbud_core.events import user_channel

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
        # Subscribe before announcing "ready", so nothing published after it is missed.
        pubsub = request.app.state.redis.pubsub()
        await pubsub.subscribe(user_channel(user_id))
        ready = CustomEvent(name="syncbud.stream_ready", value={"user_id": str(user_id)})
        try:
            yield ServerSentEvent(data=ready.model_dump_json(by_alias=True, exclude_none=True))
            idle = 0
            while not await request.is_disconnected():
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if msg is not None and msg.get("type") == "message":
                    idle = 0
                    data = msg["data"]
                    yield ServerSentEvent(
                        data=data.decode() if isinstance(data, bytes) else str(data)
                    )
                    continue
                idle += 1
                if request.app.state.stream_once and idle >= 3:  # tests: end once quiet
                    return
                await asyncio.sleep(0)
        finally:
            await pubsub.unsubscribe()
            await pubsub.aclose()

    return EventSourceResponse(events(), ping=HEARTBEAT_S)
