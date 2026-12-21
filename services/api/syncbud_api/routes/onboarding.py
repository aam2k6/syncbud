"""Onboarding endpoints (SRS 10.1). M0 serves mock categories (real seeds arrive in M2)."""

from __future__ import annotations

import json
from functools import cache
from importlib.resources import files

from fastapi import APIRouter, Request, status
from syncbud_schemas.api.OnboardingCategories import OnboardingCategories
from syncbud_schemas.api.OnboardingProgress import OnboardingProgress

from syncbud_api.auth import CurrentUser
from syncbud_api.db import OnboardingRun

router = APIRouter(prefix="/v1/onboarding", tags=["onboarding"])


@cache
def _mock_categories() -> OnboardingCategories:
    raw = json.loads(files("syncbud_api").joinpath("mock_onboarding.json").read_text("utf-8"))
    raw.pop("_comment", None)
    return OnboardingCategories.model_validate(raw)


@router.get("/categories", response_model=OnboardingCategories)
async def categories() -> OnboardingCategories:
    return _mock_categories()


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
