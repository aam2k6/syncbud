"""Signed bearer tokens (FR-ONB-2, SRS 2.2). No cookies are used.

Two token types: `guest` and `account` (after the OAuth upgrade, D-065). A token works only for
a user of its own kind, so a guest token stops working once that guest is upgraded or merged.
"""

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
ACCOUNT_TYPE = "account"
CLOCK_SKEW_S = 30
TYPE_FOR_KIND = {"guest": TOKEN_TYPE, "oauth": ACCOUNT_TYPE}


@dataclass(frozen=True, slots=True)
class IssuedToken:
    token: str
    expires_at: datetime


def issue_token(
    user_id: uuid.UUID, secret: str, ttl_days: int, typ: str = TOKEN_TYPE
) -> IssuedToken:
    now = datetime.now(UTC)
    exp = now + timedelta(days=ttl_days)
    claims = {"sub": str(user_id), "typ": typ, "aud": AUDIENCE, "iat": now, "exp": exp}
    return IssuedToken(jwt.encode(claims, secret, algorithm=ALGORITHM), exp)


def verify_token(token: str, secret: str) -> tuple[uuid.UUID, str]:
    """Return the user id and token type; raise ``jwt.InvalidTokenError`` otherwise."""
    claims = jwt.decode(
        token,
        secret,
        algorithms=[ALGORITHM],
        audience=AUDIENCE,
        options={"require": ["sub", "exp", "iat", "aud", "typ"]},
        # A clock that steps back (WSL2, NTP) made a token just issued "not yet valid" (iat)
        leeway=CLOCK_SKEW_S,
    )
    typ = claims.get("typ")
    if typ not in TYPE_FOR_KIND.values():
        raise jwt.InvalidTokenError("wrong token type")
    try:
        return uuid.UUID(str(claims["sub"])), str(typ)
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
        user_id, typ = verify_token(token, state.settings.guest_token_secret)
    except jwt.InvalidTokenError as exc:
        raise _unauthorized("invalid token") from exc
    user: User | None = await state.users.get(user_id)
    if user is None:
        raise _unauthorized("unknown user")
    if TYPE_FOR_KIND[user.kind] != typ:  # e.g. a guest token after its guest was upgraded
        raise _unauthorized("token no longer valid: sign in again")
    await state.users.touch(user.id)
    return user


CurrentUser = Annotated[User, Depends(current_user)]
