"""Per-user live events: workers publish, the API's SSE stream forwards (D-006, FR-UI-1).

Payloads are AG-UI events in wire form (JSON). Redis pub/sub is fire-and-forget: the HTTP
endpoints always return a full snapshot, so a missed event only delays an update.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from ag_ui.core import CustomEvent


def user_channel(user_id: uuid.UUID | str) -> str:
    return f"syncbud:events:{user_id}"


def compile_progress(
    aim_id: uuid.UUID | str, stage: str, message: str, concepts_so_far: int
) -> str:
    value = {
        "aim_id": str(aim_id),
        "stage": stage,
        "message": message[:280],
        "concepts_so_far": max(concepts_so_far, 0),
    }
    return CustomEvent(name="syncbud.compile_progress", value=value).model_dump_json(
        by_alias=True, exclude_none=True
    )


def hobby_status(
    hobby_id: uuid.UUID | str,
    status: str,
    label: str,
    node_path: list[str] | None = None,
    archetype: str | None = None,
    invite: str | None = None,
) -> str:
    """FR-PROF-4: the drawer and switcher update live as a hobby resolves. A thin or unknown
    hobby names its fallback archetype and the one-line invite (FR-INT-9)."""
    value: dict[str, Any] = {
        "hobby_id": str(hobby_id),
        "status": status,
        "label": label[:80],
        "node_path": node_path or [],
    }
    if archetype:
        value["archetype"] = archetype
        value["invite"] = (invite or "")[:200]
    return CustomEvent(name="syncbud.hobby_status", value=value).model_dump_json(
        by_alias=True, exclude_none=True
    )


async def publish(redis: Any, user_id: uuid.UUID | str, payload: str) -> None:
    await redis.publish(user_channel(user_id), payload)


def decode(raw: bytes | str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(raw)
    return data
