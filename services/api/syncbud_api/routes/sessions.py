"""Guest sessions and stream tickets (FR-ONB-2)."""

from __future__ import annotations

from fastapi import APIRouter, Request, status
from syncbud_schemas.api.Me import Me
from syncbud_schemas.api.SessionCreated import SessionCreated
from syncbud_schemas.api.StreamTicket import StreamTicket

from syncbud_api.auth import CurrentUser, issue_token
from syncbud_api.tickets import issue_ticket

router = APIRouter(prefix="/v1", tags=["sessions"])


@router.post("/sessions", status_code=status.HTTP_201_CREATED, response_model=SessionCreated)
async def create_session(request: Request) -> SessionCreated:
    """Create a guest learner. No signup wall, no cookie: the token is returned in the body."""
    state = request.app.state
    user = await state.users.create_guest()
    issued = issue_token(
        user.id, state.settings.guest_token_secret, state.settings.guest_token_ttl_days
    )
    return SessionCreated.model_validate(
        {
            "user_id": str(user.id),
            "token": issued.token,
            "token_type": "bearer",
            "expires_at": issued.expires_at.isoformat(),
        }
    )


@router.get("/me", response_model=Me)
async def me(user: CurrentUser) -> Me:
    return Me.model_validate(
        {
            "user_id": str(user.id),
            "kind": user.kind,
            "onboarding_completed": user.onboarding_completed_at is not None,
        }
    )


@router.post("/stream-tickets", status_code=status.HTTP_201_CREATED, response_model=StreamTicket)
async def create_stream_ticket(request: Request, user: CurrentUser) -> StreamTicket:
    state = request.app.state
    ticket, expires_at = await issue_ticket(
        state.redis, user.id, state.settings.stream_ticket_ttl_s
    )
    return StreamTicket.model_validate({"ticket": ticket, "expires_at": expires_at.isoformat()})
