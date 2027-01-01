"""GitHub and Google sign-in for the guest upgrade (FR-ONB-3, SRS 10.1; D-065).

Authorization code flow with PKCE (S256) and a one-time `state` kept in Redis for 10 minutes:
no cookies (FR-ONB-2). The web app sends the learner to `authorize_url`, the provider sends
them back to the web app's callback page, which posts `code` and `state` to the API with the
guest's bearer token. Only the provider's stable user id is kept (GitHub `id`, Google `sub`):
no email, name or avatar (data minimisation).

A provider is offered only when its client id and secret are set. `mock` (tests and the e2e
stack only, like D-018) accepts `mock:<id>` codes without any network call.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx
import jwt

STATE_TTL_S = 600
STATE_PREFIX = "oauth:state:"
MOCK_ENVS = frozenset({"local", "test", "ci"})
_SUB = re.compile(r"[A-Za-z0-9_.-]{1,255}")


class OAuthError(Exception):
    """The provider refused the code, or answered with something unusable."""


@dataclass(frozen=True, slots=True)
class Identity:
    provider: str
    sub: str


class Provider(Protocol):
    @property
    def name(self) -> str: ...

    def authorize_url(self, state: str, challenge: str, redirect_uri: str) -> str: ...

    async def exchange(
        self, http: httpx.AsyncClient, code: str, verifier: str, redirect_uri: str
    ) -> Identity: ...


def pkce_pair() -> tuple[str, str]:
    """RFC 7636: a 43-character verifier and its S256 challenge."""
    verifier = secrets.token_urlsafe(32)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _sub(value: object) -> str:
    sub = str(value) if isinstance(value, (str, int)) and not isinstance(value, bool) else ""
    if not _SUB.fullmatch(sub):
        raise OAuthError("no usable user id")
    return sub


@dataclass(frozen=True, slots=True)
class GitHub:
    """docs.github.com/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps (PKCE since
    2025-07). No scope: the public profile's numeric `id` is all that is read."""

    client_id: str
    client_secret: str
    name: str = "github"

    def authorize_url(self, state: str, challenge: str, redirect_uri: str) -> str:
        q = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "allow_signup": "true",
        }
        return "https://github.com/login/oauth/authorize?" + urlencode(q)

    async def exchange(
        self, http: httpx.AsyncClient, code: str, verifier: str, redirect_uri: str
    ) -> Identity:
        r = await http.post(
            "https://github.com/login/oauth/access_token",
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": verifier,
            },
            headers={"Accept": "application/json"},
        )
        body = _json(r)
        token = body.get("access_token")
        if r.status_code != 200 or not isinstance(token, str) or not token:
            raise OAuthError(f"github token exchange failed: {body.get('error', r.status_code)}")
        u = await http.get(
            "https://api.github.com/user",
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        if u.status_code != 200:
            raise OAuthError(f"github user lookup failed: {u.status_code}")
        return Identity(self.name, _sub(_json(u).get("id")))


@dataclass(frozen=True, slots=True)
class Google:
    """developers.google.com/identity/openid-connect/openid-connect, server flow. Scope
    `openid` only. The ID token comes straight from Google's token endpoint over TLS with the
    client secret, so (per Google's docs) its signature need not be checked again; issuer,
    audience and expiry still are."""

    client_id: str
    client_secret: str
    name: str = "google"

    def authorize_url(self, state: str, challenge: str, redirect_uri: str) -> str:
        q = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(q)

    async def exchange(
        self, http: httpx.AsyncClient, code: str, verifier: str, redirect_uri: str
    ) -> Identity:
        r = await http.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "code": code,
                "code_verifier": verifier,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            },
        )
        body = _json(r)
        id_token = body.get("id_token")
        if r.status_code != 200 or not isinstance(id_token, str):
            raise OAuthError(f"google token exchange failed: {body.get('error', r.status_code)}")
        try:
            claims = jwt.decode(
                id_token,
                # PyJWT turns every other check off with the signature check: re-enable them.
                options={
                    "verify_signature": False,
                    "verify_aud": True,
                    "verify_iss": True,
                    "verify_exp": True,
                    "require": ["sub", "aud", "iss", "exp"],
                },
                audience=self.client_id,
                issuer=["https://accounts.google.com", "accounts.google.com"],
            )
        except jwt.InvalidTokenError as exc:
            raise OAuthError(f"google id token rejected: {exc}") from exc
        return Identity(self.name, _sub(claims.get("sub")))


@dataclass(frozen=True, slots=True)
class Mock:
    """Tests and the e2e stack: the "provider" sends the learner straight back with a code
    `mock:<id>`; any other code is refused. Never registered outside local, test and ci."""

    name: str = "mock"

    def authorize_url(self, state: str, challenge: str, redirect_uri: str) -> str:
        code = f"mock:{uuid.uuid4().hex}"
        return redirect_uri + "?" + urlencode({"code": code, "state": state})

    async def exchange(
        self, http: httpx.AsyncClient, code: str, verifier: str, redirect_uri: str
    ) -> Identity:
        prefix, _, sub = code.partition(":")
        if prefix != "mock":
            raise OAuthError("mock codes start with mock:")
        return Identity(self.name, _sub(sub))


def _json(r: httpx.Response) -> dict[str, Any]:
    try:
        body = r.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def providers_from_env(env: str, environ: Mapping[str, str] | None = None) -> dict[str, Provider]:
    """The providers this deployment offers: those with both client id and secret set."""
    e = os.environ if environ is None else environ
    out: dict[str, Provider] = {}
    if e.get("GITHUB_CLIENT_ID") and e.get("GITHUB_CLIENT_SECRET"):
        out["github"] = GitHub(e["GITHUB_CLIENT_ID"], e["GITHUB_CLIENT_SECRET"])
    if e.get("GOOGLE_CLIENT_ID") and e.get("GOOGLE_CLIENT_SECRET"):
        out["google"] = Google(e["GOOGLE_CLIENT_ID"], e["GOOGLE_CLIENT_SECRET"])
    if e.get("SYNCBUD_OAUTH_MOCK") == "1":
        if env not in MOCK_ENVS:
            raise RuntimeError("SYNCBUD_OAUTH_MOCK is allowed only in local, test and ci")
        out["mock"] = Mock()
    return out


@dataclass(frozen=True, slots=True)
class Pending:
    guest_id: uuid.UUID
    provider: str
    verifier: str


async def save_state(redis: Any, pending: Pending) -> str:
    state = secrets.token_urlsafe(32)
    value = json.dumps(
        {"guest": str(pending.guest_id), "provider": pending.provider, "verifier": pending.verifier}
    )
    await redis.set(STATE_PREFIX + state, value, ex=STATE_TTL_S)
    return state


async def take_state(redis: Any, state: str) -> Pending | None:
    """One use only: the state is deleted as it is read (GETDEL)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", state):
        return None
    raw = await redis.getdel(STATE_PREFIX + state)
    if raw is None:
        return None
    d = json.loads(raw)
    return Pending(uuid.UUID(d["guest"]), str(d["provider"]), str(d["verifier"]))
