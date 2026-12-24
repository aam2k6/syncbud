from __future__ import annotations

from fastapi.testclient import TestClient
from syncbud_api.db import InMemoryUserRepository

from .conftest import bearer

STEPS = {"aim": 9000, "categories": 8000, "favourites": 30000, "versus": 12000, "preview": 6000}


def test_categories_are_the_twelve_cards(client: TestClient) -> None:
    body = client.get("/v1/onboarding/categories").json()
    ids = [c["id"] for c in body["categories"]]
    assert len(ids) == 12
    assert ids[-1] == "something_else"
    assert all(len(c["suggestions"]) == 12 for c in body["categories"])
    games = next(c for c in body["categories"] if c["id"] == "games")
    assert {"Among Us", "Minecraft", "League of Legends", "Valorant"} <= {
        s["label"] for s in games["suggestions"]
    }  # the onboarding e2e picks these


def test_FR_ONB_1_completing_onboarding_marks_the_learner(
    client: TestClient, token: str, users: InMemoryUserRepository
) -> None:
    assert client.get("/v1/me", headers=bearer(token)).json()["onboarding_completed"] is False
    r = client.post(
        "/v1/onboarding/progress",
        headers=bearer(token),
        json={
            "step_timings": STEPS,
            "skipped_steps": [],
            "hobby_count": 2,
            "teach_plain": False,
            "completed": True,
        },
    )
    assert r.status_code == 204
    assert client.get("/v1/me", headers=bearer(token)).json()["onboarding_completed"] is True
    assert users.runs[0].step_timings == STEPS


def test_partial_progress_does_not_complete(client: TestClient, token: str) -> None:
    client.post(
        "/v1/onboarding/progress",
        headers=bearer(token),
        json={
            "step_timings": {"aim": 1},
            "skipped_steps": ["aim"],
            "hobby_count": 0,
            "teach_plain": False,
            "completed": False,
        },
    )
    assert client.get("/v1/me", headers=bearer(token)).json()["onboarding_completed"] is False


def test_progress_rejects_unknown_steps(client: TestClient, token: str) -> None:
    r = client.post(
        "/v1/onboarding/progress",
        headers=bearer(token),
        json={
            "step_timings": {"signup": 1},
            "skipped_steps": [],
            "hobby_count": 0,
            "teach_plain": False,
            "completed": False,
        },
    )
    assert r.status_code == 422


def test_D_067_categories_omit_follow_ups_instead_of_null(client: TestClient) -> None:
    """The web app's zod schema allows an array or no key; null broke every card."""
    body = client.get("/v1/onboarding/categories").json()
    chips = [s for c in body["categories"] for s in c["suggestions"]]
    assert all(s.get("follow_ups", []) is not None for s in chips)
    assert any("follow_ups" in s for s in chips) and any("follow_ups" not in s for s in chips)
