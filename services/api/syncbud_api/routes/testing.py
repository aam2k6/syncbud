"""Answer keys for the end-to-end test (D-018). NEVER in production.

Registered only when SYNCBUD_E2E_ANSWER_KEY=1 and SYNCBUD_ENV is local, test or ci; the app
refuses to start with the flag anywhere else. The browser cannot know a correct answer (keys
stay on the server, D-014), so the Playwright loop test asks here. The answer still comes from
the kernels (`solve`) or the stored rubric key: nothing is computed in the test.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Request
from syncbud_core.store import LearningStore

from syncbud_api.auth import CurrentUser

ALLOWED_ENVS = frozenset({"local", "test", "ci"})
router = APIRouter(prefix="/v1/test", tags=["test-only"], include_in_schema=False)


@router.get("/answer/{item_id}")
async def answer_key(item_id: uuid.UUID, request: Request, user: CurrentUser) -> dict[str, str]:
    store: LearningStore = request.app.state.store
    item = await store.get_item(item_id)
    if item is None or item.user_id != user.id:
        raise HTTPException(404, "not found")
    if item.kind == "rubric":
        mcq = (item.payload or {}).get("mcq")
        if not mcq:
            raise HTTPException(404, "no key")
        return {"answer": f"o{mcq['correct']}"}
    out = await request.app.state.kernels.run(item.kind, "solve", {"item": item.payload})
    return {"answer": str(out["expected"])}


@router.post("/concepts/{concept_id}/preparing", status_code=204)
async def mark_preparing(concept_id: uuid.UUID, request: Request, user: CurrentUser) -> None:
    """D-036 e2e: put a compiled concept back into "preparing" (no fill job is queued)."""
    store: LearningStore = request.app.state.store
    concept = await store.get_concept(concept_id)
    aim = await store.get_aim(concept.aim_id) if concept else None
    if concept is None or aim is None or aim.user_id != user.id:
        raise HTTPException(404, "not found")
    await store.mark_preparing(concept_id)
