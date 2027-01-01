"""Signed guest bearer tokens (FR-ONB-2, SRS 2.2). No cookies are used."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status

from syncbud_api.db import User

ALGORITHM = "HS256"
AUDIENCE = "syncbud-api"
TOKEN_TYPE = "guest"  # noqa: S105 - a JWT "typ" claim, not a secret


@dataclass(frozen=True, slots=True)
class IssuedToken:
    token: str
    expires_at: datetime


def issue_token(user_id: uuid.UUID, secret: str, ttl_days: int) -> IssuedToken:
    now = datetime.now(UTC)
    exp = now + timedelta(days=ttl_days)
    claims = {"sub": str(user_id), "typ": TOKEN_TYPE, "aud": AUDIENCE, "iat": now, "exp": exp}
    return IssuedToken(jwt.encode(claims, secret, algorithm=ALGORITHM), exp)


# A clock that steps back a little must not refuse a fresh token: the web app answers a 401
# with a new guest, and the learner would lose everything (D-102).
LEEWAY_S = 60


def verify_token(token: str, secret: str) -> uuid.UUID:
    """Return the user id in a valid token; raise ``jwt.InvalidTokenError`` otherwise."""
    claims = jwt.decode(
        token,
        secret,
        algorithms=[ALGORITHM],
        audience=AUDIENCE,
        leeway=LEEWAY_S,
        options={"require": ["sub", "exp", "iat", "aud", "typ"]},
    )
    if claims.get("typ") != TOKEN_TYPE:
        raise jwt.InvalidTokenError("wrong token type")
    try:
        return uuid.UUID(str(claims["sub"]))
    except ValueError as exc:
        raise jwt.InvalidTokenError("bad subject") from exc


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def current_user(request: Request) -> User:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthorized("missing bearer token")
    state = request.app.state
    try:
        user_id = verify_token(token, state.settings.guest_token_secret)
    except jwt.InvalidTokenError as exc:
        raise _unauthorized("invalid token") from exc
    user: User | None = await state.users.get(user_id)
    if user is None:
        raise _unauthorized("unknown user")
    await state.users.touch(user.id)
    return user


CurrentUser = Annotated[User, Depends(current_user)]
