from __future__ import annotations

import pytest
from ag_ui.encoder import EventEncoder
from syncbud_core.a2ui import CATALOG_ID, InvalidA2uiMessageError, activity_event

CREATE = {"version": "1.0", "createSurface": {"surfaceId": "s1", "catalogId": CATALOG_ID}}
MATH = {
    "version": "1.0",
    "updateComponents": {
        "surfaceId": "s1",
        "components": [{"id": "root", "component": "MathBlock", "tex": "a^2+b^2=c^2"}],
    },
}


def test_FR_UI_1_activity_event_carries_validated_v1_messages() -> None:
    event = activity_event("s1", [CREATE, MATH])
    wire = EventEncoder().encode(event)
    assert '"type":"ACTIVITY_SNAPSHOT"' in wire
    assert '"activityType":"a2ui"' in wire
    assert event.content == {"messages": [CREATE, MATH]}


@pytest.mark.parametrize(
    "bad",
    [
        {"version": "0.9", "createSurface": {"surfaceId": "s1", "catalogId": CATALOG_ID}},
        {
            "version": "1.0",
            "updateComponents": {
                "surfaceId": "s1",
                "components": [{"id": "r", "component": "Script", "src": "x"}],
            },
        },
        {**CREATE, "deleteSurface": {"surfaceId": "s1"}},
    ],
)
def test_FR_UI_3_invalid_messages_never_leave_the_server(bad: dict[str, object]) -> None:
    with pytest.raises(InvalidA2uiMessageError):
        activity_event("s1", [bad])


def test_messages_must_target_the_activity_surface() -> None:
    other = {"version": "1.0", "deleteSurface": {"surfaceId": "s2"}}
    with pytest.raises(InvalidA2uiMessageError):
        activity_event("s1", [CREATE, other])
