"""Guest upgrade with GitHub or Google (FR-ONB-3, SRS 10.1; D-065). See syncbud_api.oauth."""

from __future__ import annotations

import structlog
from fastapi import APIRouter, HTTPException, Request
from syncbud_core.profile.service import ProfileService
from syncbud_schemas.api.AccountSession import AccountSession
from syncbud_schemas.api.AuthCallback import AuthCallback
from syncbud_schemas.api.AuthProviders import AuthProviders
from syncbud_schemas.api.AuthStart import AuthStart

from syncbud_api import oauth
from syncbud_api.auth import ACCOUNT_TYPE, CurrentUser, issue_token

router = APIRouter(prefix="/v1/auth", tags=["auth"])
log = structlog.get_logger()


def _provider(request: Request, name: str) -> oauth.Provider:
    found: oauth.Provider | None = request.app.state.oauth.get(name)
    if found is None:
        raise HTTPException(404, "sign-in with this provider is not set up")
    return found


def _redirect_uri(request: Request, name: str) -> str:
    return f"{request.app.state.settings.web_url}/auth/callback/{name}"


@router.get("/providers", response_model=AuthProviders)
async def providers(request: Request) -> AuthProviders:
    return AuthProviders.model_validate({"providers": sorted(request.app.state.oauth)})


@router.post("/{provider}/start", response_model=AuthStart)
async def start(provider: str, request: Request, user: CurrentUser) -> AuthStart:
    p = _provider(request, provider)
    if user.kind != "guest":
        raise HTTPException(409, "already signed in")
    verifier, challenge = oauth.pkce_pair()
    state = await oauth.save_state(
        request.app.state.redis, oauth.Pending(user.id, p.name, verifier)
    )
    url = p.authorize_url(state, challenge, _redirect_uri(request, p.name))
    return AuthStart.model_validate({"authorize_url": url})


@router.post("/{provider}/callback", response_model=AccountSession)
async def callback(
    provider: str, body: AuthCallback, request: Request, user: CurrentUser
) -> AccountSession:
    p = _provider(request, provider)
    state = request.app.state
    pending = await oauth.take_state(state.redis, body.state)
    # The state must have been started by this guest, for this provider (CSRF, login swap).
    if pending is None or pending.guest_id != user.id or pending.provider != p.name:
        raise HTTPException(400, "sign-in expired or was started elsewhere: try again")
    try:
        ident = await p.exchange(
            state.oauth_http, body.code, pending.verifier, _redirect_uri(request, p.name)
        )
    except oauth.OAuthError as exc:
        log.warning("auth.exchange_failed", provider=p.name, error=str(exc))
        raise HTTPException(400, "the provider did not confirm the sign-in: try again") from exc
    try:
        account, merged = await state.users.link_oauth(user.id, ident.provider, ident.sub)
    except LookupError as exc:
        raise HTTPException(409, "already signed in") from exc
    if merged:  # the account's preference weights now include the guest's choices
        await ProfileService(state.profiles).refit(account.id)
    log.info("auth.linked", provider=p.name, merged=merged)
    issued = issue_token(
        account.id,
        state.settings.guest_token_secret,
        state.settings.guest_token_ttl_days,
        ACCOUNT_TYPE,
    )
    return AccountSession.model_validate(
        {
            "user_id": str(account.id),
            "token": issued.token,
            "token_type": "bearer",
            "expires_at": issued.expires_at.isoformat(),
            "merged": merged,
            "onboarding_completed": account.onboarding_completed_at is not None,
        }
    )
