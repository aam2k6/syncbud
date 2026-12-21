"""A2UI v1.0 messages carried as AG-UI events (FR-UI-1, ADR-001).

Convention (ADR-001): one AG-UI ``ACTIVITY_SNAPSHOT`` event per batch of A2UI
messages, with ``activityType = "a2ui"``, ``messageId`` = the surface id and
``content = {"messages": [...]}``. The browser feeds the messages, in order, to
the A2UI message processor. Every message is validated against the generated
schema before it is sent; an invalid message never leaves the server.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

from ag_ui.core import ActivitySnapshotEvent
from pydantic import ValidationError
from syncbud_schemas.a2ui.A2uiMessage import A2uiMessage

PROTOCOL_VERSION: Final = "1.0"
CATALOG_ID: Final = "https://syncbud.dev/catalogs/learning/v1.json"
ACTIVITY_TYPE: Final = "a2ui"

__all__ = [
    "ACTIVITY_TYPE",
    "CATALOG_ID",
    "PROTOCOL_VERSION",
    "InvalidA2uiMessageError",
    "activity_event",
    "validate_message",
]


class InvalidA2uiMessageError(ValueError):
    """Raised when a message does not match the pinned A2UI schema and catalog."""


def validate_message(message: dict[str, Any]) -> dict[str, Any]:
    """Validate one A2UI message and return it in wire form (aliases, no unset fields)."""
    try:
        model = A2uiMessage.model_validate(message)
    except ValidationError as exc:
        raise InvalidA2uiMessageError(str(exc)) from exc
    dumped: dict[str, Any] = model.model_dump(mode="json", by_alias=True, exclude_unset=True)
    return dumped


def activity_event(surface_id: str, messages: Sequence[dict[str, Any]]) -> ActivitySnapshotEvent:
    """Wrap validated A2UI messages for one surface in an AG-UI activity snapshot."""
    if not messages:
        raise InvalidA2uiMessageError("an activity needs at least one A2UI message")
    validated = [validate_message(m) for m in messages]
    for m in validated:
        body = next(v for k, v in m.items() if k != "version")
        if body.get("surfaceId") != surface_id:
            raise InvalidA2uiMessageError("all messages in one activity must target its surface")
    return ActivitySnapshotEvent(
        message_id=surface_id,
        activity_type=ACTIVITY_TYPE,
        content={"messages": validated},
        replace=False,
    )
