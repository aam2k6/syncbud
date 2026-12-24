"""FR-ONB-3 guest upgrade over the API, with mocked GitHub and Google (D-065). The data merge
itself is tested on Postgres (integration/test_account_merge.py)."""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from urllib.parse import parse_qs, urlparse

import fakeredis
import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from syncbud_api import oauth
from syncbud_api.db import InMemoryUserRepository
from syncbud_api.main import create_app
from syncbud_api.settings import Settings
from syncbud_core.profile.store import InMemoryProfileStore
from syncbud_core.profiler.cache import InMemoryHobbyCache
from syncbud_core.store import InMemoryLearningStore
from syncbud_core.testing import FakeKernels

from .conftest import FakeJobs, bearer

GOOGLE_ID = "google-client.apps.example"


def _id_token(sub: str, aud: str = GOOGLE_ID, iss: str = "https://accounts.google.com") -> str:
    now = int(time.time())
    claims = {"sub": sub, "aud": aud, "iss": iss, "iat": now, "exp": now + 300}
    return jwt.encode(claims, "not-checked-by-design-0123456789abcdef", algorithm="HS256")


class Providers:
    """Fake GitHub and Google endpoints; records what the API sent."""

    def __init__(self) -> None:
        self.sent: list[httpx.Request] = []
        self.github_id: object = 4242
        self.google_token = _id_token("108-google-sub")

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.sent.append(req)
        url = str(req.url)
        if url == "https://github.com/login/oauth/access_token":
            form = parse_qs(req.content.decode())
            if form.get("code") != ["good"] or not form.get("code_verifier"):
                return httpx.Response(200, json={"error": "bad_verification_code"})
            return httpx.Response(200, json={"access_token": "gho_test", "token_type": "bearer"})
        if url == "https://api.github.com/user":
            assert req.headers["Authorization"] == "Bearer gho_test"
            return httpx.Response(200, json={"id": self.github_id, "login": "octo"})
        if url == "https://oauth2.googleapis.com/token":
            form = parse_qs(req.content.decode())
            assert form["grant_type"] == ["authorization_code"] and form["code_verifier"]
            return httpx.Response(200, json={"id_token": self.google_token})
        return httpx.Response(404)


@pytest.fixture
def fake() -> Providers:
    return Providers()


@pytest.fixture
def auth_client(
    settings: Settings, users: InMemoryUserRepository, fake: Providers
) -> Iterator[TestClient]:
    providers: dict[str, oauth.Provider] = {
        "github": oauth.GitHub("gh-client", "gh-secret"),
        "google": oauth.Google(GOOGLE_ID, "g-secret"),
        "mock": oauth.Mock(),
    }
    app = create_app(
        settings,
        users=users,
        redis=fakeredis.FakeAsyncRedis(server=fakeredis.FakeServer()),
        store=InMemoryLearningStore(),
        kernels=FakeKernels(),
        jobs=FakeJobs(),
        profiles=InMemoryProfileStore(),
        hobby_cache=InMemoryHobbyCache(),
        oauth_providers=providers,
        oauth_http=httpx.AsyncClient(transport=httpx.MockTransport(fake)),
    )
    with TestClient(app) as c:
        yield c


def _guest(c: TestClient) -> str:
    return str(c.post("/v1/sessions").json()["token"])


def _start(c: TestClient, token: str, provider: str) -> dict[str, list[str]]:
    r = c.post(f"/v1/auth/{provider}/start", headers=bearer(token))
    assert r.status_code == 200, r.text
    return parse_qs(urlparse(r.json()["authorize_url"]).query)


def _sign_in(c: TestClient, token: str, sub: str) -> dict[str, object]:
    state = _start(c, token, "mock")["state"][0]
    r = c.post(
        "/v1/auth/mock/callback",
        json={"code": f"mock:{sub}", "state": state},
        headers=bearer(token),
    )
    assert r.status_code == 200, r.text
    body: dict[str, object] = r.json()
    return body


def test_FR_ONB_3_providers_are_offered_only_when_configured() -> None:
    assert oauth.providers_from_env("test", {}) == {}
    both = {"GITHUB_CLIENT_ID": "a", "GITHUB_CLIENT_SECRET": "b", "GOOGLE_CLIENT_ID": "c"}
    assert set(oauth.providers_from_env("test", both)) == {"github"}  # Google lacks its secret
    assert set(oauth.providers_from_env("ci", {"SYNCBUD_OAUTH_MOCK": "1"})) == {"mock"}
    with pytest.raises(RuntimeError, match="only in local"):
        oauth.providers_from_env("production", {"SYNCBUD_OAUTH_MOCK": "1"})


def test_FR_ONB_3_unconfigured_provider_is_404(client: TestClient, token: str) -> None:
    assert client.get("/v1/auth/providers").json() == {"providers": []}
    assert client.post("/v1/auth/github/start", headers=bearer(token)).status_code == 404


def test_FR_ONB_3_github_authorize_url_uses_pkce_and_no_scope(auth_client: TestClient) -> None:
    q = _start(auth_client, _guest(auth_client), "github")
    assert q["client_id"] == ["gh-client"] and q["code_challenge_method"] == ["S256"]
    assert len(q["code_challenge"][0]) == 43 and "scope" not in q
    assert q["redirect_uri"] == ["http://localhost:3000/auth/callback/github"]


def test_FR_ONB_3_new_github_identity_upgrades_the_guest_in_place(
    auth_client: TestClient, users: InMemoryUserRepository, fake: Providers
) -> None:
    guest = _guest(auth_client)
    guest_id = auth_client.get("/v1/me", headers=bearer(guest)).json()["user_id"]
    state = _start(auth_client, guest, "github")["state"][0]
    r = auth_client.post(
        "/v1/auth/github/callback", json={"code": "good", "state": state}, headers=bearer(guest)
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user_id"] == guest_id and body["merged"] is False
    assert users.identities[("github", "4242")] == uuid.UUID(guest_id)
    me = auth_client.get("/v1/me", headers=bearer(body["token"])).json()
    assert me["kind"] == "oauth"
    # the old guest token no longer works for the upgraded learner
    assert auth_client.get("/v1/me", headers=bearer(guest)).status_code == 401
    # the client secret went to GitHub's token endpoint only
    assert all("gh-secret" not in r.content.decode() for r in fake.sent[1:])


def test_FR_ONB_3_google_reads_sub_from_the_id_token(auth_client: TestClient) -> None:
    guest = _guest(auth_client)
    state = _start(auth_client, guest, "google")["state"][0]
    r = auth_client.post(
        "/v1/auth/google/callback", json={"code": "any", "state": state}, headers=bearer(guest)
    )
    assert r.status_code == 200, r.text


def test_FR_ONB_3_google_id_token_for_another_client_is_refused(
    auth_client: TestClient, fake: Providers
) -> None:
    fake.google_token = _id_token("108", aud="someone-else")
    guest = _guest(auth_client)
    state = _start(auth_client, guest, "google")["state"][0]
    r = auth_client.post(
        "/v1/auth/google/callback", json={"code": "any", "state": state}, headers=bearer(guest)
    )
    assert r.status_code == 400
    assert auth_client.get("/v1/me", headers=bearer(guest)).json()["kind"] == "guest"


def test_FR_ONB_3_refused_code_leaves_the_guest_as_is(auth_client: TestClient) -> None:
    guest = _guest(auth_client)
    state = _start(auth_client, guest, "github")["state"][0]
    r = auth_client.post(
        "/v1/auth/github/callback", json={"code": "bad", "state": state}, headers=bearer(guest)
    )
    assert r.status_code == 400
    assert auth_client.get("/v1/me", headers=bearer(guest)).json()["kind"] == "guest"


def test_FR_ONB_3_state_is_single_use_and_bound_to_guest_and_provider(
    auth_client: TestClient,
) -> None:
    a, b = _guest(auth_client), _guest(auth_client)
    state = _start(auth_client, a, "mock")["state"][0]
    other = auth_client.post(  # another guest replays a's state: refused, and it is now spent
        "/v1/auth/mock/callback", json={"code": "mock:x1", "state": state}, headers=bearer(b)
    )
    assert other.status_code == 400
    again = auth_client.post(
        "/v1/auth/mock/callback", json={"code": "mock:x1", "state": state}, headers=bearer(a)
    )
    assert again.status_code == 400
    state = _start(auth_client, a, "mock")["state"][0]
    wrong = auth_client.post(  # started for mock, finished as github
        "/v1/auth/github/callback", json={"code": "good", "state": state}, headers=bearer(a)
    )
    assert wrong.status_code == 400
    fresh = _start(auth_client, a, "mock")["state"][0]
    unknown = "A" * 43
    assert unknown != fresh
    r = auth_client.post(
        "/v1/auth/mock/callback", json={"code": "mock:x1", "state": unknown}, headers=bearer(a)
    )
    assert r.status_code == 400


def test_FR_ONB_3_known_identity_merges_the_guest_into_the_account(
    auth_client: TestClient, users: InMemoryUserRepository
) -> None:
    first = _guest(auth_client)
    auth_client.post(
        "/v1/onboarding/progress",
        json={
            "step_timings": {"aim": 10},
            "skipped_steps": [],
            "hobby_count": 1,
            "teach_plain": False,
            "completed": True,
        },
        headers=bearer(first),
    )
    account = _sign_in(auth_client, first, "same-person")
    assert account["merged"] is False and account["onboarding_completed"] is True

    second = _guest(auth_client)  # same person, new device
    second_id = auth_client.get("/v1/me", headers=bearer(second)).json()["user_id"]
    again = _sign_in(auth_client, second, "same-person")
    assert again["merged"] is True and again["user_id"] == account["user_id"]
    assert again["onboarding_completed"] is True  # not asked to onboard again
    assert uuid.UUID(second_id) not in users.users  # the guest is gone
    assert auth_client.get("/v1/me", headers=bearer(second)).status_code == 401
    assert auth_client.get("/v1/me", headers=bearer(str(again["token"]))).status_code == 200


def test_FR_ONB_3_signed_in_learner_cannot_start_again(auth_client: TestClient) -> None:
    account = _sign_in(auth_client, _guest(auth_client), "p1")
    r = auth_client.post("/v1/auth/mock/start", headers=bearer(str(account["token"])))
    assert r.status_code == 409


def test_D_065_merge_never_switches_the_online_ai_opt_in_on() -> None:
    from datetime import UTC, datetime

    from syncbud_api.db import User, merged_flags

    t1, t2 = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC)
    acc = User(uuid.uuid4(), "oauth", onboarding_completed_at=None, hosted_notes_opt_in=False)
    guest = User(uuid.uuid4(), "guest", onboarding_completed_at=t2, hosted_notes_opt_in=True)
    assert merged_flags(acc, guest) == (t2, False)
    acc.onboarding_completed_at, acc.hosted_notes_opt_in = t1, True
    assert merged_flags(acc, guest) == (t1, True)


def test_FR_ONB_3_mock_and_github_reject_unusable_ids() -> None:
    with pytest.raises(oauth.OAuthError):
        oauth._sub(True)
    with pytest.raises(oauth.OAuthError):
        oauth._sub("has space")
    assert oauth._sub(4242) == "4242"


@pytest.mark.parametrize(
    "token",
    [
        _id_token("108", iss="https://evil.example"),
        jwt.encode(
            {"sub": "108", "aud": GOOGLE_ID, "iss": "accounts.google.com", "exp": 1},
            "k" * 32,
            algorithm="HS256",
        ),
    ],
    ids=["wrong-issuer", "expired"],
)
def test_FR_ONB_3_google_id_token_issuer_and_expiry_are_checked(
    auth_client: TestClient, fake: Providers, token: str
) -> None:
    fake.google_token = token
    guest = _guest(auth_client)
    state = _start(auth_client, guest, "google")["state"][0]
    r = auth_client.post(
        "/v1/auth/google/callback", json={"code": "any", "state": state}, headers=bearer(guest)
    )
    assert r.status_code == 400


def test_NFR_SEC_1_a_token_survives_a_clock_step_back_but_not_a_forged_future_one() -> None:
    """The local clock stepping back (WSL2 resync) made a token just issued "not yet
    valid"; a small leeway absorbs that, and a token issued far ahead is still refused."""
    from datetime import UTC, datetime, timedelta

    from syncbud_api.auth import AUDIENCE, CLOCK_SKEW_S, TOKEN_TYPE, verify_token

    secret = "s" * 40
    user = uuid.uuid4()

    def token(ahead_s: int) -> str:
        now = datetime.now(UTC) + timedelta(seconds=ahead_s)
        claims = {
            "sub": str(user),
            "typ": TOKEN_TYPE,
            "aud": AUDIENCE,
            "iat": now,
            "exp": now + timedelta(days=1),
        }
        return jwt.encode(claims, secret, algorithm="HS256")

    assert verify_token(token(5), secret) == (user, TOKEN_TYPE)
    with pytest.raises(jwt.ImmatureSignatureError):
        verify_token(token(CLOCK_SKEW_S + 60), secret)
