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
from urllib.parse import unquote

import httpx
import structlog
from syncbud_schemas.HobbySchema import HobbySchema

from .. import events
from ..profile.store import ProfileStore
from ..retrieval.documents import Document
from ..retrieval.wikipedia import extracts
from . import archetypes, extraction, linking, seeds, sources, tree
from .cache import HobbyCache, HobbyNode, category_node_id
from .tree import Node as TreeNode

log = structlog.get_logger()

THIN_ELEMENTS = 3  # a lean schema with fewer cited elements is "thin sources" (FR-INT-9)
WIKI = "https://en.wikipedia.org/wiki/"


async def _article(http: httpx.AsyncClient, qid: str) -> Document | None:
    title = await tree.enwiki_title(http, qid)
    if not title:
        return None
    docs = await extracts(http, [title])
    return docs[0] if docs else None


async def _page(http: httpx.AsyncClient, title: str) -> Document | None:
    docs = await extracts(http, [title])
    return docs[0] if docs else None


def node_title(n: HobbyNode) -> str | None:
    """The Wikipedia title kept in a node's source URL; a category's title falls back to the
    article of the same name ("Category:Chess openings" -> "Chess openings")."""
    for url in n.source_urls:
        if url.startswith(WIKI):
            return unquote(url[len(WIKI) :]).replace("_", " ").removeprefix("Category:")
    return None


_tree_children = tree.children  # the `tree` field below shadows the module in the class body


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
    page: Callable[[httpx.AsyncClient, str], Awaitable[Document | None]] = _page
    children: Callable[..., Awaitable[list[TreeNode]]] = _tree_children
    links: Callable[[httpx.AsyncClient, str], Awaitable[sources.ItemLinks]] = sources.item_links


@dataclass(frozen=True, slots=True)
class Resolution:
    status: str
    node_path: list[uuid.UUID]
    label: str
    schema_cached: bool = False
    refresh: bool = False  # the cached schema is older than 30 days: queue a refresh
    archetype: str | None = None  # FR-INT-9: the fallback for thin or unknown hobbies


async def picked(deps: ProfilerDeps, text: str, qid: str) -> linking.Link | None:
    """FR-HOB-10: the learner picked this item (seed chip or search result). Its label and
    description come from the seed file or Wikidata, never from the client."""
    for cat in seeds.load():
        for s in seeds.seeds(cat):
            if s.qid == qid:
                return linking.Link(text, qid, s.name, s.description, "linked", "seed pick")
    info = await linking.describe(deps.http, [qid])
    if qid not in info:
        return None
    label, desc = info[qid]
    return linking.Link(text, qid, label, desc, "linked", "picked from search")


async def resolve(
    deps: ProfilerDeps,
    user_id: uuid.UUID,
    hobby_id: uuid.UUID,
    text: str,
    category: str,
    qid: str | None = None,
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
    found = (await picked(deps, text, qid) if qid else None) or await deps.link(
        deps.http, deps.router, text, category
    )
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
    new_rules = cached is not None and cached.fetched_at >= sources.RULES_SINCE
    links = sources.ItemLinks() if new_rules else await deps.links(deps.http, found.qid)
    if cached is not None:
        n = len(cached.schema.get("elements", []))
        if new_rules or not sources.outdated(cached.fetched_at, n, THIN_ELEMENTS, links.person):
            s = "ready" if n >= THIN_ELEMENTS else "thin_sources"
            res = await _finish(deps, hobby_id, status, s, found.label, path, fallback)
            return Resolution(res.status, path, found.label, True, cached.stale(), res.archetype)
    n = await _extract_l1(
        deps, l1.id, found.label, found.qid, links, await deps.article(deps.http, found.qid)
    )
    s = "ready" if n >= THIN_ELEMENTS else "thin_sources"
    return await _finish(deps, hobby_id, status, s, found.label, path, fallback)


async def _links(deps: ProfilerDeps, qid: str | None) -> sources.ItemLinks:
    return await deps.links(deps.http, qid) if qid else sources.ItemLinks()


async def _extract(
    deps: ProfilerDeps,
    node_id: uuid.UUID,
    label: str,
    depth: int,
    links: sources.ItemLinks,
    doc: Document | None,
    lean: bool = True,
    qid: str | None = None,
) -> HobbySchema | None:
    """A schema from the item's article, plus its parent's for a thin one, people by their
    work only (D-069); every pass (lean, full, deeper nodes) goes through here. None when
    there is nothing usable. Stores nothing."""
    src = await sources.gather(
        deps.http, links, doc, deps.article, extraction.own_chars, qid=qid or ""
    )
    if src.doc is None and src.extra is None:
        return None
    try:
        return await extraction.extract(
            deps.router, node_id, label, depth, src.doc, lean, extra=src.extra, person=src.person
        )
    except ValueError:  # no usable passages
        log.info("profiler.no_passages", node=str(node_id))
        return None


async def _extract_l1(
    deps: ProfilerDeps,
    node_id: uuid.UUID,
    label: str,
    qid: str,
    links: sources.ItemLinks,
    doc: Document | None,
) -> int:
    """The lean L1 schema, stored. Returns the number of cited elements (0: none stored)."""
    schema = await _extract(deps, node_id, label, 1, links, doc, qid=qid)
    if schema is None:
        return 0
    await deps.cache.put_schema(node_id, schema.model_dump(mode="json"), True, datetime.now(UTC))
    return len(schema.elements)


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


MAX_DEPTH = 3  # L0..L3


async def deepen(
    deps: ProfilerDeps, user_id: uuid.UUID, hobby_id: uuid.UUID, node_id: uuid.UUID
) -> Resolution:
    """FR-PROF-2 "Go deeper": the hobby now names an L2 or L3 node (already on its path).
    Cache that node's next chips, then its own lean schema (FR-INT-3 is per node)."""
    hobby = next((h for h in await deps.profiles.hobbies(user_id) if h.id == hobby_id), None)
    node = await deps.cache.get_node(node_id)
    if hobby is None or node is None:
        raise LookupError(f"hobby {hobby_id} or node {node_id} is gone")
    path = list(hobby.node_path)
    category = archetypes_category(path)
    fallback = archetypes.BY_CATEGORY.get(category, "game")

    async def status(s: str, label: str, p: list[uuid.UUID]) -> None:
        thin = s in ("thin_sources", "not_found")
        payload = events.hobby_status(
            hobby_id,
            s,
            label,
            [str(x) for x in p],
            fallback if thin else None,
            archetypes.INVITE.format(label=label[:60]) if thin else None,
        )
        await deps.publish(user_id, payload)

    await status("resolving", node.label, path)
    title = node_title(node)
    if node.depth < MAX_DEPTH and not await deps.cache.children(node.id):
        kids = await deps.children(deps.http, TreeNode(node.label, node.depth, node.qid, title))
        for kid in kids:
            urls = [WIKI + kid.title.replace(" ", "_")] if kid.title else []
            await deps.cache.put_node(
                HobbyNode(uuid.uuid4(), kid.label, kid.depth, kid.qid, "", node.id, urls)
            )
    cached = await deps.cache.schema(node.id)
    if cached is not None:
        n = len(cached.schema.get("elements", []))
    else:
        doc = await (deps.article(deps.http, node.qid) if node.qid else _none())
        if doc is None and title:
            doc = await deps.page(deps.http, title)
        schema = await _extract(
            deps, node.id, node.label, node.depth, await _links(deps, node.qid), doc, qid=node.qid
        )
        n = len(schema.elements) if schema else 0
        if schema is not None:
            await deps.cache.put_schema(
                node.id, schema.model_dump(mode="json"), True, datetime.now(UTC)
            )
    s = "ready" if n >= THIN_ELEMENTS else "thin_sources"
    return await _finish(deps, hobby_id, status, s, node.label, path, fallback)


async def _none() -> None:
    return None


def archetypes_category(path: list[uuid.UUID]) -> str:
    """The onboarding category behind a path's L0 node (fixed ids, see category_node_id)."""
    for cat in archetypes.BY_CATEGORY:
        if path and path[0] == category_node_id(cat):
            return cat
    return "something_else"


async def fill(deps: ProfilerDeps, node_id: uuid.UUID) -> str:
    """FR-INT-3: the full schema (8-14 cited elements) replaces the lean one in the
    background. "full" if written; "kept" when the newest schema is already full or there is
    none; "thin" when the full pass found fewer elements than the lean one (lean stays)."""
    node = await deps.cache.get_node(node_id)
    cached = await deps.cache.schema(node_id)
    if node is None or cached is None or not cached.lean:
        return "kept"
    doc = await (deps.article(deps.http, node.qid) if node.qid else _none())
    title = node_title(node)
    if doc is None and title:
        doc = await deps.page(deps.http, title)
    links = await _links(deps, node.qid)
    schema = await _extract(
        deps, node.id, node.label, node.depth, links, doc, lean=False, qid=node.qid
    )
    if schema is None:
        return "thin"
    if len(schema.elements) <= len(cached.schema.get("elements", [])):
        log.info("profiler.full_not_better", node=str(node_id), n=len(schema.elements))
        return "thin"
    await deps.cache.put_schema(node.id, schema.model_dump(mode="json"), False, datetime.now(UTC))
    return "full"
