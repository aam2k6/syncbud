"""Uploads, aims, concept map, concepts and actions (SRS 10.1, FR-AIM-*, FR-UI-*).

Every response is built from the generated schemas, so it is validated before it leaves.
Learners only ever see their own aims, concepts and items (404 otherwise, never 403, so ids
cannot be probed).
"""

from __future__ import annotations

import asyncio
import re
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from syncbud_core.a2ui import builders
from syncbud_core.compiler.kernels import KernelCallError, UnreadableAnswerError
from syncbud_core.learning import Loop, LoopError, node_states, oracle_of, start_concept
from syncbud_core.retrieval.documents import MAX_UPLOAD_BYTES, UploadError, parse_upload, sniff
from syncbud_core.store import Aim, Concept, LearningStore
from syncbud_schemas.api.ActionRequest import ActionRequest
from syncbud_schemas.api.ActionResult import ActionResult
from syncbud_schemas.api.AimCreate import AimCreate
from syncbud_schemas.api.AimList import AimList
from syncbud_schemas.api.AimMap import AimMap
from syncbud_schemas.api.AimSummary import AimSummary
from syncbud_schemas.api.ConceptView import ConceptView
from syncbud_schemas.api.UploadCreated import UploadCreated

from syncbud_api import ratelimit
from syncbud_api.auth import CurrentUser

router = APIRouter(prefix="/v1", tags=["learning"])
NOT_FOUND = "not found"


def _store(request: Request) -> LearningStore:
    store: LearningStore = request.app.state.store
    return store


def _loop(request: Request) -> Loop:
    return Loop(_store(request), request.app.state.kernels)


def _summary(aim: Aim) -> AimSummary:
    return AimSummary.model_validate(
        {
            "aim_id": str(aim.id),
            "text": aim.text,
            "status": aim.status,
            "message": builders.plain(aim.message, 280) if aim.message else None,
            "concept_count": aim.concept_count,
            "created_at": aim.created_at.isoformat(),
        }
    )


async def _own_aim(request: Request, user_id: uuid.UUID, aim_id: uuid.UUID) -> Aim:
    aim = await _store(request).get_aim(aim_id)
    if aim is None or aim.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return aim


async def _own_concept(request: Request, user_id: uuid.UUID, concept_id: uuid.UUID) -> Concept:
    concept = await _store(request).get_concept(concept_id)
    if concept is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    await _own_aim(request, user_id, concept.aim_id)
    return concept


# ---- uploads ------------------------------------------------------------------------------

_SAFE_NAME = re.compile(r"[^\w .()-]")


def _filename(raw: str) -> str:
    name = _SAFE_NAME.sub("_", raw.replace("\\", "/").rsplit("/", 1)[-1]).strip(" .")[:200]
    return name or "upload"


@router.post("/uploads", status_code=status.HTTP_201_CREATED, response_model=UploadCreated)
async def upload(
    request: Request,
    user: CurrentUser,
    filename: Annotated[str, Query(min_length=1, max_length=200)],
) -> UploadCreated:
    """The file is the raw request body (no multipart parser needed, D-013), at most 10 MB."""
    await ratelimit.enforce(request, user.id, ratelimit.UPLOADS)
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Files can be at most 10 MB.")
    buf = bytearray()
    async for part in request.stream():
        buf += part
        if len(buf) > MAX_UPLOAD_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Files can be at most 10 MB.")
    data = bytes(buf)
    name = _filename(filename)
    try:
        kind = sniff(data) if data.strip() else "empty"
        if kind == "empty":
            raise UploadError("The file is empty.")
        await asyncio.to_thread(
            parse_upload, name, data
        )  # reject unreadable files now, not mid-compile
    except UploadError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    api_kind = (
        "pdf" if kind == "pdf" else ("md" if name.lower().endswith((".md", ".markdown")) else "txt")
    )
    up = await _store(request).create_upload(user.id, name, api_kind, data)
    return UploadCreated.model_validate(
        {
            "upload_id": str(up.id),
            "filename": builders.plain(name, 200),
            "kind": api_kind,
            "size": up.size,
        }
    )


# ---- aims ---------------------------------------------------------------------------------


@router.post("/aims", status_code=status.HTTP_202_ACCEPTED, response_model=AimSummary)
async def create_aim(body: AimCreate, request: Request, user: CurrentUser) -> AimSummary:
    await ratelimit.enforce(request, user.id, ratelimit.AIMS, ratelimit.LLM)
    text = " ".join(body.text.split())
    if len(text) < 3:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Describe what you want to learn."
        )
    upload_ids = [str(u) for u in (body.upload_ids or [])]
    if upload_ids and len(await _store(request).get_uploads(user.id, upload_ids)) != len(
        set(upload_ids)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    aim = await _store(request).create_aim(user.id, text, sorted(set(upload_ids)))
    await request.app.state.jobs.compile(aim.id)
    return _summary(aim)


@router.get("/aims", response_model=AimList)
async def list_aims(request: Request, user: CurrentUser) -> AimList:
    return AimList.model_validate(
        {
            "aims": [
                _summary(a).model_dump(mode="json")
                for a in await _store(request).list_aims(user.id)
            ]
        }
    )


@router.get("/aims/{aim_id}", response_model=AimSummary)
async def get_aim(aim_id: uuid.UUID, request: Request, user: CurrentUser) -> AimSummary:
    return _summary(await _own_aim(request, user.id, aim_id))


# Routes that carry A2UI messages leave unset optional fields out: the web gate (zod, from the
# same JSON Schemas) rejects `null` where a field must be an object or absent.
@router.get("/aims/{aim_id}/map", response_model=AimMap, response_model_exclude_unset=True)
async def aim_map(
    aim_id: uuid.UUID, request: Request, user: CurrentUser, response: Response
) -> AimMap:
    store = _store(request)
    aim = await _own_aim(request, user.id, aim_id)
    concepts = await store.concepts(aim.id)
    states = await store.states(user.id, [c.id for c in concepts])
    ns = node_states(concepts, states)
    start = start_concept(concepts, states)
    rows = [
        {
            "concept_id": str(c.id),
            "node_id": c.node_id,
            "label": builders.plain(c.label, 120) or "Concept",
            "summary": builders.plain(c.summary, 280),
            "state": ns[c.node_id],
            "oracle": oracle_of(c),
            "score": round(min(max(states[c.id].score if c.id in states else 0.0, 0.0), 1.0), 4),
        }
        for c in concepts
    ]
    a2ui: list[dict[str, Any]] = []
    if concepts:
        a2ui = builders.concept_graph(
            f"map_{aim.id.hex}",
            "Concept map",
            [(c.node_id, c.label, ns[c.node_id]) for c in concepts],
            [(p, c.node_id) for c in concepts for p in c.prereqs],
            start.node_id if start else None,
        )
    sources = [
        {"kind": s["kind"], "title": s["title"], "url": s["url"]}
        for s in await store.graph_sources(aim.id)
    ]
    response.headers["Cache-Control"] = "no-store"
    return AimMap.model_validate(
        {
            "aim": _summary(aim).model_dump(mode="json"),
            "type_mix": aim.aim_type,
            "concepts": rows,
            "start_concept_id": str(start.id) if start else None,
            "sources": sources,
            "a2ui": a2ui,
        }
    )


# ---- concepts and actions -------------------------------------------------------------------


def _kernel_unavailable(exc: Exception) -> HTTPException:
    return HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE, "The checker is busy. Please try again."
    )


PREPARING = "This concept is still being prepared. Try another one; it will be ready soon."


def _not_preparing(concept: Concept) -> Concept:
    """D-036: a concept with placeholder details has no lesson or questions yet."""
    if concept.preparing:
        raise HTTPException(status.HTTP_409_CONFLICT, PREPARING)
    return concept


@router.get("/concepts/{concept_id}", response_model=ConceptView, response_model_exclude_unset=True)
async def get_concept(concept_id: uuid.UUID, request: Request, user: CurrentUser) -> ConceptView:
    concept = _not_preparing(await _own_concept(request, user.id, concept_id))
    try:
        return ConceptView.model_validate(await _loop(request).view(user.id, concept))
    except (KernelCallError, OSError) as exc:
        raise _kernel_unavailable(exc) from exc


@router.post(
    "/concepts/{concept_id}/start", response_model=ConceptView, response_model_exclude_unset=True
)
async def start(concept_id: uuid.UUID, request: Request, user: CurrentUser) -> ConceptView:
    concept = _not_preparing(await _own_concept(request, user.id, concept_id))
    try:
        return ConceptView.model_validate(await _loop(request).start(user.id, concept))
    except (KernelCallError, OSError) as exc:
        raise _kernel_unavailable(exc) from exc


@router.post("/actions", response_model=ActionResult, response_model_exclude_unset=True)
async def act(body: ActionRequest, request: Request, user: CurrentUser) -> ActionResult:
    try:
        item_id = uuid.UUID(body.item_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from exc
    try:
        result = await _loop(request).act(
            user.id, item_id, body.name, body.answer, body.component_id
        )
    except LoopError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND) from exc
    except UnreadableAnswerError as exc:  # D-103: the question stays open
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except (KernelCallError, OSError) as exc:
        raise _kernel_unavailable(exc) from exc
    return ActionResult.model_validate(result)
