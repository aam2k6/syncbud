"""FR-INT-10 / FR-PROF-4: a hobby resolves in the background and reports each status."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from syncbud_core import events
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.llm.transport import ChatReply, ChatRequest
from syncbud_core.profile.service import ProfileService
from syncbud_core.profile.store import InMemoryProfileStore
from syncbud_core.profiler import sources
from syncbud_core.profiler.cache import InMemoryHobbyCache, category_node_id
from syncbud_core.profiler.linking import Link
from syncbud_core.profiler.pipeline import ProfilerDeps, deepen, fill, node_title, resolve
from syncbud_core.profiler.tree import Node
from syncbud_core.retrieval.documents import Document, Section

P = (
    "Each player begins with sixteen pieces: one king, one queen, two rooks, two knights, "
    "two bishops and eight pawns, and the player with the white pieces always moves first."
)
REPLY = {
    "elements": [
        {
            "kind": "entity",
            "name": "King",
            "description": "d",
            "passage": "1",
            "quote": "one king, one queen, two rooks",
        },
        {
            "kind": "rule",
            "name": "White first",
            "description": "d",
            "passage": "1",
            "quote": "the player with the white pieces always moves first",
        },
        {
            "kind": "entity",
            "name": "Pawns",
            "description": "d",
            "passage": "1",
            "quote": "two bishops and eight pawns",
        },
    ]
}


class Model:
    def __init__(self, reply: dict[str, Any]) -> None:
        self.reply, self.calls = reply, 0

    async def complete(self, req: ChatRequest) -> ChatReply:
        self.calls += 1
        return ChatReply(json.dumps(self.reply))


class Setup:
    def __init__(self, qid: str | None, reply: dict[str, Any] = REPLY, doc: bool = True) -> None:
        self.model = Model(reply)
        self.cache = InMemoryHobbyCache()
        self.store = InMemoryProfileStore()
        self.events: list[dict[str, Any]] = []
        self.lookups = {"link": 0, "tree": 0, "article": 0}
        self.links_by_qid: dict[str, sources.ItemLinks] = {}
        self.qid, self.doc = qid, doc

    async def link(self, http: Any, router: Any, text: str, category: str) -> Link:
        self.lookups["link"] += 1
        return Link(text, self.qid, "Chess" if self.qid else text, "game", "linked")

    async def tree(self, http: Any, category: str, label: str, qid: str | None) -> Node:
        self.lookups["tree"] += 1
        kids = [Node("Chess openings", 2, None, "Chess openings", "category")]
        return Node(category, 0, children=[Node(label, 1, qid, children=kids)])

    async def article(self, http: Any, qid: str) -> Document | None:
        self.lookups["article"] += 1
        url = "https://en.wikipedia.org/wiki/Chess"
        return Document("Chess", "wikipedia", [Section("Chess", P)], url) if self.doc else None

    async def publish(self, user_id: uuid.UUID, payload: str) -> None:
        self.events.append(events.decode(payload)["value"])

    def deps(self) -> ProfilerDeps:
        router = Router(
            RouterConfig(local=Provider("l", "ollama_chat/t", hosted=False)), self.model
        )
        return ProfilerDeps(
            httpx.AsyncClient(),
            router,
            self.cache,
            self.store,
            self.publish,
            self.link,
            self.tree,
            self.article,
            links=self.item_links,
        )

    async def item_links(self, http: httpx.AsyncClient, qid: str) -> sources.ItemLinks:
        """No network: plain items unless a test says otherwise (D-069)."""
        self.lookups["links"] = self.lookups.get("links", 0) + 1
        return self.links_by_qid.get(qid, sources.ItemLinks())


async def add(s: Setup, user: uuid.UUID, text: str = "chess") -> uuid.UUID:
    h = await ProfileService(s.store).add(user, text, [category_node_id("games")], "onboarding")
    return h.id


async def test_FR_INT_10_a_linked_hobby_becomes_ready_from_its_lean_schema() -> None:
    s, user = Setup("Q718"), uuid.uuid4()
    hid = await add(s, user)
    res = await resolve(s.deps(), user, hid, "chess", "games")
    assert res.status == "ready" and not res.schema_cached and res.archetype is None
    assert "archetype" not in s.events[-1]
    (row,) = await s.store.hobbies(user)
    assert row.status == "ready" and row.node_path == res.node_path
    assert res.node_path[0] == category_node_id("games")
    assert [e["status"] for e in s.events] == ["resolving", "ready"]
    assert s.events[-1]["node_path"] == [str(x) for x in res.node_path]
    l1 = res.node_path[1]
    assert [n.label for n in await s.cache.children(l1)] == ["Chess openings"]
    cached = await s.cache.schema(l1)
    assert cached is not None and cached.lean and len(cached.schema["elements"]) == 3


async def test_FR_INT_4_the_second_learner_gets_the_cached_schema_without_a_model_call() -> None:
    s = Setup("Q718")
    a, b = uuid.uuid4(), uuid.uuid4()
    await resolve(s.deps(), a, await add(s, a), "chess", "games")
    calls, lookups = s.model.calls, dict(s.lookups)
    res = await resolve(s.deps(), b, await add(s, b, "Chess"), "Chess", "games")
    assert res.status == "ready" and res.schema_cached and not res.refresh
    assert s.model.calls == calls  # no extraction
    assert s.lookups["tree"] == lookups["tree"] and s.lookups["article"] == lookups["article"]
    assert s.lookups.get("links", 0) == lookups.get("links", 0)  # D-069 schema: no lookup


async def test_FR_INT_4_a_stale_schema_is_served_and_a_refresh_is_flagged() -> None:
    s, user = Setup("Q718"), uuid.uuid4()
    res = await resolve(s.deps(), user, await add(s, user), "chess", "games")
    l1 = res.node_path[1]
    old = datetime.now(UTC) - timedelta(days=40)
    s.cache.schemas = [
        type(x)(x.id, x.node_id, x.version, x.lean, x.schema, old) for x in s.cache.schemas
    ]
    other = uuid.uuid4()
    again = await resolve(s.deps(), other, await add(s, other), "chess", "games")
    assert again.status == "ready" and again.refresh and again.node_path[1] == l1


async def test_FR_INT_9_few_cited_elements_mean_thin_sources() -> None:
    s, user = Setup("Q1", reply={"elements": REPLY["elements"][:2]}), uuid.uuid4()
    res = await resolve(s.deps(), user, await add(s, user), "chess", "games")
    assert res.status == "thin_sources" and res.archetype == "game"
    assert s.events[-1]["archetype"] == "game" and "one line" in s.events[-1]["invite"]
    s2, user2 = Setup("Q2", doc=False), uuid.uuid4()
    res2 = await resolve(s2.deps(), user2, await add(s2, user2), "chess", "games")
    assert res2.status == "thin_sources" and s2.model.calls == 0


async def test_FR_INT_1_unlinked_text_is_a_free_text_node_not_found() -> None:
    s, user = Setup(None), uuid.uuid4()
    res = await resolve(s.deps(), user, await add(s, user, "zorbing"), "zorbing", "games")
    assert res.status == "not_found" and len(res.node_path) == 2 and res.archetype == "game"
    l1 = await s.cache.get_node(res.node_path[1])
    assert l1 is not None and l1.qid is None and l1.label == "zorbing"
    assert s.lookups["tree"] == 0 and s.model.calls == 0


async def test_FR_INT_10_errors_leave_the_hobby_resolving_for_a_retry() -> None:
    s, user = Setup("Q718"), uuid.uuid4()
    hid = await add(s, user)

    async def broken(http: Any, qid: str) -> Document | None:
        raise httpx.ConnectError("wikipedia unreachable")

    deps = s.deps()
    deps.article = broken
    with pytest.raises(httpx.ConnectError):
        await resolve(deps, user, hid, "chess", "games")
    (row,) = await s.store.hobbies(user)
    assert row.status == "resolving" and [e["status"] for e in s.events] == ["resolving"]


async def test_FR_PROF_2_going_deeper_caches_the_next_chips_and_the_nodes_schema() -> None:
    s, user = Setup("Q718"), uuid.uuid4()
    hid = await add(s, user)
    deps = s.deps()
    res = await resolve(deps, user, hid, "chess", "games")
    (l2,) = await s.cache.children(res.node_path[1])
    assert node_title(l2) == "Chess openings"
    svc = ProfileService(s.store)
    await svc.go_deeper(user, hid, l2.id, l2.parent_id, l2.label)
    asked: list[str] = []

    async def kids(http: Any, node: Node) -> list[Node]:
        asked.append(node.label)
        return [Node("Sicilian Defence", 3, "Q1", "Sicilian Defence")]

    async def page(http: Any, title: str) -> Document | None:
        url = "https://en.wikipedia.org/wiki/Chess_openings"
        return Document(title, "wikipedia", [Section(title, P)], url)

    deps.children, deps.page = kids, page
    out = await deepen(deps, user, hid, l2.id)
    assert out.status == "ready" and asked == ["Chess openings"]
    (l3,) = await s.cache.children(l2.id)
    assert (l3.label, l3.depth, l3.qid) == ("Sicilian Defence", 3, "Q1")
    cached = await s.cache.schema(l2.id)
    assert cached is not None and cached.schema["depth"] == 2
    (row,) = await s.store.hobbies(user)
    assert row.label == "Chess openings" and row.node_path[-1] == l2.id and row.status == "ready"
    with pytest.raises(ValueError, match="one level below"):
        await svc.go_deeper(user, hid, uuid.uuid4(), res.node_path[1], "x")  # not below L2
    await svc.remove(user, hid)
    with pytest.raises(LookupError):
        await deepen(deps, user, hid, l2.id)


async def test_FR_HOB_10_a_seed_pick_skips_linking_and_uses_the_seed_label() -> None:
    s, user = Setup("Q999"), uuid.uuid4()
    hid = await add(s, user, "Chess")
    res = await resolve(s.deps(), user, hid, "Chess", "games", qid="Q718")
    assert s.lookups["link"] == 0 and res.status == "ready"
    l1 = await s.cache.get_node(res.node_path[1])
    assert l1 is not None and (l1.qid, l1.label) == ("Q718", "Chess")  # display name, D-064


async def test_FR_HOB_10_an_unknown_picked_item_falls_back_to_linking() -> None:
    s, user = Setup("Q718"), uuid.uuid4()
    deps = s.deps()
    deps.http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"entities": {}}))
    )
    res = await resolve(deps, user, await add(s, user), "chess", "games", qid="Q123456789")
    assert s.lookups["link"] == 1 and res.node_path and res.status == "ready"


async def test_FR_INT_3_the_full_schema_replaces_the_lean_one_only_when_richer() -> None:
    s, user = Setup("Q718"), uuid.uuid4()
    res = await resolve(s.deps(), user, await add(s, user), "chess", "games")
    l1 = res.node_path[1]
    assert await fill(s.deps(), l1) == "thin"  # the same 3 elements: lean stays
    extra = {
        "kind": "entity",
        "name": "Sixteen pieces",
        "description": "d",
        "passage": "1",
        "quote": "Each player begins with sixteen pieces",
    }
    s.model.reply = {"elements": [*REPLY["elements"], extra]}
    assert await fill(s.deps(), l1) == "full"
    cached = await s.cache.schema(l1)
    assert cached is not None and not cached.lean and len(cached.schema["elements"]) == 4
    assert await fill(s.deps(), l1) == "kept"
    assert await fill(s.deps(), uuid.uuid4()) == "kept"  # an unknown node: nothing to do
