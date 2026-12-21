from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient
from syncbud_api.auth import ALGORITHM, AUDIENCE

from .conftest import SECRET, bearer


def test_FR_ONB_2_guest_token_is_bearer_not_cookie(client: TestClient) -> None:
    r = client.post("/v1/sessions")
    assert r.status_code == 201
    body = r.json()
    assert body["token_type"] == "bearer"
    assert "set-cookie" not in {k.lower() for k in r.headers}
    me = client.get("/v1/me", headers=bearer(body["token"]))
    assert me.status_code == 200
    assert me.json() == {
        "user_id": body["user_id"],
        "kind": "guest",
        "onboarding_completed": False,
        "hosted_notes_opt_in": False,
    }


def test_FR_ONB_2_requests_without_token_are_rejected(client: TestClient) -> None:
    r = client.get("/v1/me")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def test_tampered_token_is_rejected(client: TestClient, token: str) -> None:
    head, payload, sig = token.split(".")
    flipped = sig[:-2] + ("AA" if sig[-2:] != "AA" else "BB")
    assert client.get("/v1/me", headers=bearer(f"{head}.{payload}.{flipped}")).status_code == 401


def test_token_signed_with_other_secret_is_rejected(client: TestClient) -> None:
    now = datetime.now(UTC)
    forged = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "typ": "guest",
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + timedelta(days=1),
        },
        "another-secret-0123456789-0123456789-abc",
        algorithm=ALGORITHM,
    )
    assert client.get("/v1/me", headers=bearer(forged)).status_code == 401


def test_expired_token_is_rejected(client: TestClient) -> None:
    created = client.post("/v1/sessions").json()
    now = datetime.now(UTC)
    expired = jwt.encode(
        {
            "sub": created["user_id"],
            "typ": "guest",
            "aud": AUDIENCE,
            "iat": now - timedelta(days=31),
            "exp": now - timedelta(days=1),
        },
        SECRET,
        algorithm=ALGORITHM,
    )
    assert client.get("/v1/me", headers=bearer(expired)).status_code == 401


def test_alg_none_token_is_rejected(client: TestClient) -> None:
    created = client.post("/v1/sessions").json()
    unsigned = jwt.encode(
        {"sub": created["user_id"], "typ": "guest", "aud": AUDIENCE}, key=None, algorithm="none"
    )
    assert client.get("/v1/me", headers=bearer(unsigned)).status_code == 401


def test_cors_allows_only_configured_origin(client: TestClient) -> None:
    ok = client.options(
        "/v1/sessions",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = client.options(
        "/v1/sessions",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in bad.headers


def test_ADR_008_notes_opt_in_is_off_by_default_and_per_learner(client: TestClient) -> None:
    a = client.post("/v1/sessions").json()["token"]
    b = client.post("/v1/sessions").json()["token"]
    assert client.get("/v1/me", headers=bearer(a)).json()["hosted_notes_opt_in"] is False
    r = client.patch("/v1/me/settings", json={"hosted_notes_opt_in": True}, headers=bearer(a))
    assert r.status_code == 200 and r.json()["hosted_notes_opt_in"] is True
    assert client.get("/v1/me", headers=bearer(a)).json()["hosted_notes_opt_in"] is True
    assert client.get("/v1/me", headers=bearer(b)).json()["hosted_notes_opt_in"] is False
    bad = client.patch(
        "/v1/me/settings", json={"hosted_notes_opt_in": True, "x": 1}, headers=bearer(a)
    )
    assert bad.status_code == 422
    assert client.patch("/v1/me/settings", json={"hosted_notes_opt_in": False}).status_code == 401
