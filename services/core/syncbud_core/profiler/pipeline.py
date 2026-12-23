"""FR-INT-10, FR-PROF-4: resolve one learner hobby in the background.

link (FR-INT-1) -> L0 category and L1 item nodes in the global cache (FR-INT-4) -> L2
children (FR-INT-2) -> the lean L1 schema (FR-INT-3), extracted only on a cache miss -> status.
A hobby is Ready once its lean schema has at least THIN_ELEMENTS cited elements; fewer means
thin sources (FR-INT-9 falls back to an archetype); unlinked text is "not found" (a free-text
L1 node). A stale cached schema is used at once and a refresh is flagged. Errors leave the
hobby "resolving" and propagate, so the job can be retried; they never mislabel a hobby.
Every status change is published as a `hobby_status` event.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
import structlog

from .. import events
from ..profile.store import ProfileStore
from ..retrieval.documents import Document
from ..retrieval.wikipedia import extracts
from . import archetypes, extraction, linking, tree
from .cache import HobbyCache, HobbyNode, category_node_id

log = structlog.get_logger()

THIN_ELEMENTS = 3  # a lean schema with fewer cited elements is "thin sources" (FR-INT-9)
WIKI = "https://en.wikipedia.org/wiki/"


async def _article(http: httpx.AsyncClient, qid: str) -> Document | None:
    title = await tree.enwiki_title(http, qid)
    if not title:
        return None
    docs = await extracts(http, [title])
    return docs[0] if docs else None


@dataclass
class ProfilerDeps:
    http: httpx.AsyncClient
    router: Any
    cache: HobbyCache
    profiles: ProfileStore
    publish: Callable[[uuid.UUID, str], Awaitable[None]]  # (user_id, event payload)
    link: Callable[..., Awaitable[linking.Link]] = linking.link
    tree: Callable[..., Awaitable[tree.Node]] = tree.build
    article: Callable[[httpx.AsyncClient, str], Awaitable[Document | None]] = _article


@dataclass(frozen=True, slots=True)
class Resolution:
    status: str
    node_path: list[uuid.UUID]
    label: str
    schema_cached: bool = False
    refresh: bool = False  # the cached schema is older than 30 days: queue a refresh
    archetype: str | None = None  # FR-INT-9: the fallback for thin or unknown hobbies


async def resolve(
    deps: ProfilerDeps, user_id: uuid.UUID, hobby_id: uuid.UUID, text: str, category: str
) -> Resolution:
    fallback = archetypes.BY_CATEGORY.get(category, "game")

    async def status(s: str, label: str, path: list[uuid.UUID]) -> None:
        thin = s in ("thin_sources", "not_found")
        payload = events.hobby_status(
            hobby_id,
            s,
            label,
            [str(p) for p in path],
            fallback if thin else None,
            archetypes.INVITE.format(label=label[:60]) if thin else None,
        )
        await deps.publish(user_id, payload)

    await status("resolving", text, [])
    l0 = await deps.cache.put_node(HobbyNode(category_node_id(category), category, 0))
    found = await deps.link(deps.http, deps.router, text, category)
    if found.qid is None:  # FR-INT-1: a free-text L1 node with low confidence
        l1 = await deps.cache.put_node(HobbyNode(uuid.uuid4(), found.label, 1, None, "", l0.id))
        path = [l0.id, l1.id]
        return await _finish(deps, hobby_id, status, "not_found", found.label, path, fallback)
    l1 = await deps.cache.put_node(
        HobbyNode(uuid.uuid4(), found.label, 1, found.qid, found.description, l0.id)
    )
    path = [l0.id, l1.id]
    if not await deps.cache.children(l1.id):
        root = await deps.tree(deps.http, category, found.label, found.qid)
        for kid in root.children[0].children if root.children else []:
            urls = [WIKI + kid.title.replace(" ", "_")] if kid.title else []
            await deps.cache.put_node(
                HobbyNode(uuid.uuid4(), kid.label, 2, kid.qid, "", l1.id, urls)
            )
    cached = await deps.cache.schema(l1.id)
    if cached is not None:
        n = len(cached.schema.get("elements", []))
        s = "ready" if n >= THIN_ELEMENTS else "thin_sources"
        res = await _finish(deps, hobby_id, status, s, found.label, path, fallback)
        return Resolution(res.status, path, found.label, True, cached.stale(), res.archetype)
    doc = await deps.article(deps.http, found.qid)
    n = 0
    if doc is not None:
        try:
            schema = await extraction.extract(deps.router, l1.id, found.label, 1, doc, lean=True)
        except ValueError:  # no usable passages
            log.info("profiler.no_passages", qid=found.qid)
        else:
            n = len(schema.elements)
            await deps.cache.put_schema(
                l1.id, schema.model_dump(mode="json"), True, datetime.now(UTC)
            )
    s = "ready" if n >= THIN_ELEMENTS else "thin_sources"
    return await _finish(deps, hobby_id, status, s, found.label, path, fallback)


async def _finish(
    deps: ProfilerDeps,
    hobby_id: uuid.UUID,
    status: Callable[[str, str, list[uuid.UUID]], Awaitable[None]],
    s: str,
    label: str,
    path: list[uuid.UUID],
    fallback: str,
) -> Resolution:
    await deps.profiles.update_hobby(hobby_id, status=s, node_path=path)
    await status(s, label, path)
    log.info("profiler.resolved", hobby_id=str(hobby_id), status=s)
    return Resolution(s, path, label, archetype=None if s == "ready" else fallback)
