"""Onboarding endpoints (SRS 10.1). Categories and chips come from the seed file (FR-HOB-2)."""

from __future__ import annotations

from functools import cache

from fastapi import APIRouter, Request, status
from syncbud_core.profiler import seeds
from syncbud_schemas.api.OnboardingCategories import OnboardingCategories
from syncbud_schemas.api.OnboardingProgress import OnboardingProgress

from syncbud_api.auth import CurrentUser
from syncbud_api.db import OnboardingRun

router = APIRouter(prefix="/v1/onboarding", tags=["onboarding"])


@cache
def _categories() -> OnboardingCategories:
    return OnboardingCategories.model_validate({"categories": seeds.categories()})


# exclude_unset: a chip without follow-ups has no `follow_ups` key, never null (D-067)
@router.get("/categories", response_model=OnboardingCategories, response_model_exclude_unset=True)
async def categories() -> OnboardingCategories:
    return _categories()


@router.post("/progress", status_code=status.HTTP_204_NO_CONTENT)
async def progress(body: OnboardingProgress, request: Request, user: CurrentUser) -> None:
    timings = body.step_timings.model_dump(exclude_none=True)
    await request.app.state.users.record_onboarding(
        OnboardingRun(
            user_id=user.id,
            step_timings=timings,
            skipped_steps=list(body.skipped_steps),
            hobby_count=body.hobby_count,
            teach_plain=body.teach_plain,
            completed=body.completed,
        )
    )
