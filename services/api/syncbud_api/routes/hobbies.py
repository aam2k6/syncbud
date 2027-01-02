"""The learner's hobby profile (SRS 10.1; FR-INT-5, FR-INT-8, FR-PROF-1..4, FR-HOB-4).

Learners see only their own hobbies (404 otherwise, never 403). Adding a hobby queues the
profiler job; its progress arrives as `hobby_status` events on the stream (FR-PROF-4).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from syncbud_core.profile.models import ProfileHobby
from syncbud_core.profile.service import (
    MAX_ACTIVE,
    ProfileFullError,
    ProfileService,
    UnknownHobbyError,
    profile_hash,
)
from syncbud_core.profile.store import ProfileStore
from syncbud_core.profiler import archetypes
from syncbud_core.profiler import search as hobby_search
from syncbud_core.profiler.cache import HobbyCache, category_node_id
from syncbud_schemas.api.HobbyChildren import HobbyChildren
from syncbud_schemas.api.HobbyCreate import HobbyCreate
from syncbud_schemas.api.HobbySearch import HobbySearch
from syncbud_schemas.api.HobbyUpdate import HobbyUpdate
from syncbud_schemas.api.PairwiseRequest import PairwiseRequest
from syncbud_schemas.HobbyProfile import HobbyProfile
from syncbud_schemas.UserHobby import UserHobby

from syncbud_api import ratelimit
from syncbud_api.auth import CurrentUser

router = APIRouter(prefix="/v1", tags=["hobbies"])
NOT_FOUND = "not found"


def _service(request: Request) -> ProfileService:
    store: ProfileStore = request.app.state.profiles
    return ProfileService(store)


# L0 node ids are fixed per category, so a hobby still resolving has its category too.
CATEGORY_BY_NODE = {category_node_id(c): c for c in archetypes.BY_CATEGORY}


async def _hobby(request: Request, h: ProfileHobby) -> UserHobby:
    """The profile row plus what the UI shows (D-072): the category, the L1..L3 labels and the
    L1 item, read from the shared node cache."""
    cache: HobbyCache = request.app.state.hobby_cache
    nodes = [await cache.get_node(n) for n in h.node_path[1:]]
    l1 = nodes[0] if nodes else None
    view: dict[str, object] = {
        "id": str(h.id),
        "label": h.label,
        "node_path": [str(n) for n in h.node_path],
        "weight": h.weight,
        "status": h.status,
        "source": h.source,
        "removed_at": h.removed_at.isoformat() if h.removed_at else None,
        "labels": [n.label[:200] for n in nodes if n is not None and n.label],
        "qid": l1.qid if l1 is not None else None,
    }
    if h.node_path and h.node_path[0] in CATEGORY_BY_NODE:
        view["category"] = CATEGORY_BY_NODE[h.node_path[0]]
    if l1 is not None and l1.description:
        view["description"] = l1.description[:300]
    return UserHobby.model_validate(view)


@router.get("/me/hobbies", response_model=HobbyProfile, response_model_exclude_unset=True)
async def my_hobbies(request: Request, user: CurrentUser) -> HobbyProfile:
    rows = await _service(request).active(user.id)
    return HobbyProfile.model_validate(
        {
            "user_id": str(user.id),
            "hobbies": [
                (await _hobby(request, h)).model_dump(mode="json", exclude_unset=True) for h in rows
            ],
            "profile_hash": profile_hash(rows),
        }
    )


@router.post(
    "/me/hobbies",
    response_model=UserHobby,
    response_model_exclude_unset=True,
    status_code=status.HTTP_201_CREATED,
)
async def add_hobby(
    request: Request, response: Response, body: HobbyCreate, user: CurrentUser
) -> UserHobby:
    await ratelimit.enforce(request, user.id, ratelimit.HOBBIES, ratelimit.LLM)
    svc = _service(request)
    active = await svc.active(user.id)
    before = {h.id for h in active}
    other_items: set[uuid.UUID] = set()
    if body.qid is not None:  # D-067: the same item picked from another card (Pokémon) is one hobby
        cache = request.app.state.hobby_cache
        for h in active:
            node = await cache.get_node(h.node_path[1]) if len(h.node_path) > 1 else None
            if node is not None and node.qid == body.qid.root:
                response.status_code = status.HTTP_200_OK
                return await _hobby(request, h)
            if node is not None and node.qid:
                other_items.add(h.id)
    try:
        h = await svc.add(
            user.id,
            body.label,
            [category_node_id(body.category)],
            body.source,
            other_items=other_items,
            picked_qid=body.qid.root if body.qid is not None else None,
        )
    except ProfileFullError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"You have {MAX_ACTIVE} hobbies, the most a profile holds. Remove one to add another.",
        ) from exc
    if h.id in before:  # the same hobby again: nothing new to profile
        response.status_code = status.HTTP_200_OK
    else:
        qid = body.qid.root if body.qid is not None else None
        await request.app.state.jobs.resolve_hobby(user.id, h.id, h.label, body.category, qid)
    return await _hobby(request, h)


@router.delete("/me/hobbies/{hobby_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_hobby(
    request: Request,
    hobby_id: uuid.UUID,
    user: CurrentUser,
    purge_history: Annotated[bool, Query()] = False,
) -> Response:
    try:
        await _service(request).remove(user.id, hobby_id, purge=purge_history)
    except UnknownHobbyError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/me/hobbies/{hobby_id}", response_model=UserHobby, response_model_exclude_unset=True)
async def update_hobby(
    request: Request, hobby_id: uuid.UUID, body: HobbyUpdate, user: CurrentUser
) -> UserHobby:
    """FR-PROF-2: go deeper to a child chip (queues that node's profiling) or rename."""
    if (body.node_id is None) == (body.label is None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "send node_id or label")
    svc = _service(request)
    try:
        if body.label is not None:
            return await _hobby(request, await svc.rename(user.id, hobby_id, body.label))
        cache: HobbyCache = request.app.state.hobby_cache
        node = await cache.get_node(uuid.UUID(str(body.node_id)))
        if node is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
        await ratelimit.enforce(request, user.id, ratelimit.HOBBIES, ratelimit.LLM)
        h = await svc.go_deeper(user.id, hobby_id, node.id, node.parent_id, node.label)
    except UnknownHobbyError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    await request.app.state.jobs.deepen_hobby(user.id, h.id, node.id)
    return await _hobby(request, h)


@router.post("/me/hobbies/pairwise", response_model=HobbyProfile, response_model_exclude_unset=True)
async def pairwise(request: Request, body: PairwiseRequest, user: CurrentUser) -> HobbyProfile:
    svc = _service(request)
    try:
        if body.kind == "reorder":
            if not body.order:
                raise ValueError("a reorder needs the new order")
            await svc.reorder(user.id, [uuid.UUID(str(x)) for x in body.order])
        else:
            if body.winner_hobby_id is None or body.loser_hobby_id is None:
                raise ValueError(f"{body.kind} needs a winner and a loser")
            win, lose = uuid.UUID(str(body.winner_hobby_id)), uuid.UUID(str(body.loser_hobby_id))
            if body.kind == "versus":
                await svc.versus(user.id, win, lose)
            else:
                await svc.override(user.id, win, lose)
    except UnknownHobbyError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return await my_hobbies(request, user)


@router.get("/hobbies/search", response_model=HobbySearch)
async def search(
    request: Request,
    user: CurrentUser,
    q: Annotated[str, Query(max_length=200)] = "",
    category: Annotated[str | None, Query(max_length=40)] = None,
) -> HobbySearch:
    """FR-HOB-3: seeds first, then Wikidata (cached; partial when Wikidata is slow)."""
    await ratelimit.enforce(request, user.id, ratelimit.SEARCH)
    hits, partial = await hobby_search.search(
        request.app.state.wiki_http, request.app.state.redis, q, category
    )
    return HobbySearch.model_validate(
        {
            "query": hobby_search.normalise(q),
            "partial": partial,
            "results": [
                {"qid": h.qid, "label": h.label, "description": h.description, "seed": h.seed}
                for h in hits
            ],
        }
    )


@router.get("/hobbies/{node_id}/children", response_model=HobbyChildren)
async def children(request: Request, node_id: uuid.UUID, user: CurrentUser) -> HobbyChildren:
    cache: HobbyCache = request.app.state.hobby_cache
    if await cache.get_node(node_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    kids = [n for n in await cache.children(node_id) if n.depth in (2, 3)][:12]
    return HobbyChildren.model_validate(
        {
            "node_id": str(node_id),
            "children": [
                {"node_id": str(n.id), "label": n.label[:120], "depth": n.depth} for n in kids
            ],
        }
    )
