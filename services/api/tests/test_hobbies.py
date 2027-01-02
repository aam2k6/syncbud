"""The learner's hobby profile over HTTP (FR-INT-5, FR-INT-8, FR-PROF-1..4, FR-HOB-4)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi.testclient import TestClient
from syncbud_core.profile.store import InMemoryProfileStore
from syncbud_core.profiler.cache import HobbyNode, InMemoryHobbyCache, category_node_id

from .conftest import FakeJobs, bearer


def add(client: TestClient, token: str, label: str, category: str = "games") -> Any:
    return client.post(
        "/v1/me/hobbies",
        json={"label": label, "category": category, "source": "onboarding"},
        headers=bearer(token),
    )


def test_FR_PROF_4_adding_a_hobby_queues_profiling_and_lists_it_resolving(
    client: TestClient, token: str, jobs: FakeJobs
) -> None:
    r = add(client, token, "Chess")
    assert r.status_code == 201, r.text
    h = r.json()
    assert h["status"] == "resolving" and h["label"] == "Chess"
    assert h["node_path"] == [str(category_node_id("games"))]
    ((_, hid, text, category),) = jobs.resolving
    assert (str(hid), text, category) == (h["id"], "Chess", "games")
    again = add(client, token, "chess")  # the same hobby: no second job
    assert again.status_code == 200 and again.json()["id"] == h["id"]
    assert len(jobs.resolving) == 1
    profile = client.get("/v1/me/hobbies", headers=bearer(token)).json()
    assert [x["id"] for x in profile["hobbies"]] == [h["id"]] and profile["profile_hash"]


def test_FR_INT_5_a_profile_holds_at_most_ten_hobbies(client: TestClient, token: str) -> None:
    for i in range(10):
        assert add(client, token, f"Hobby {i}").status_code == 201
    r = add(client, token, "One more")
    assert r.status_code == 409 and "Remove one" in r.json()["detail"]


def test_FR_PROF_3_remove_with_purge_and_others_get_404(client: TestClient, token: str) -> None:
    hid = add(client, token, "Chess").json()["id"]
    other = client.post("/v1/sessions").json()["token"]
    assert client.delete(f"/v1/me/hobbies/{hid}", headers=bearer(other)).status_code == 404
    r = client.delete(f"/v1/me/hobbies/{hid}?purge_history=true", headers=bearer(token))
    assert r.status_code == 204
    assert client.get("/v1/me/hobbies", headers=bearer(token)).json()["hobbies"] == []


def test_FR_INT_8_versus_and_reorder_change_the_weights(client: TestClient, token: str) -> None:
    a = add(client, token, "Chess").json()["id"]
    b = add(client, token, "Football", "sports").json()["id"]
    c = add(client, token, "Baking", "cooking_food").json()["id"]
    r = client.post(
        "/v1/me/hobbies/pairwise",
        json={"kind": "versus", "winner_hobby_id": b, "loser_hobby_id": a},
        headers=bearer(token),
    )
    assert r.status_code == 200, r.text
    w = {h["id"]: h["weight"] for h in r.json()["hobbies"]}
    assert w[b] > w[a]
    r = client.post(
        "/v1/me/hobbies/pairwise",
        json={"kind": "reorder", "order": [c, b, a]},
        headers=bearer(token),
    )
    assert r.status_code == 200, r.text
    w = {h["id"]: h["weight"] for h in r.json()["hobbies"]}
    assert w[c] > w[b] > w[a]
    bad = client.post(
        "/v1/me/hobbies/pairwise",
        json={"kind": "versus", "winner_hobby_id": a},
        headers=bearer(token),
    )
    assert bad.status_code == 422
    stranger = client.post(
        "/v1/me/hobbies/pairwise",
        json={"kind": "versus", "winner_hobby_id": a, "loser_hobby_id": str(uuid.uuid4())},
        headers=bearer(token),
    )
    assert stranger.status_code == 404


def test_FR_HOB_4_children_chips_come_from_the_cache(
    client: TestClient, token: str, hobby_cache: InMemoryHobbyCache
) -> None:
    import asyncio

    async def seed() -> tuple[uuid.UUID, uuid.UUID]:
        l1 = await hobby_cache.put_node(HobbyNode(uuid.uuid4(), "Chess", 1, "Q718"))
        await hobby_cache.put_node(HobbyNode(uuid.uuid4(), "Chess openings", 2, None, "", l1.id))
        return l1.id, uuid.uuid4()

    l1, missing = asyncio.run(seed())
    r = client.get(f"/v1/hobbies/{l1}/children", headers=bearer(token))
    assert r.status_code == 200, r.text
    assert [c["label"] for c in r.json()["children"]] == ["Chess openings"]
    assert client.get(f"/v1/hobbies/{missing}/children", headers=bearer(token)).status_code == 404


def test_FR_UI_6_hobby_labels_with_links_are_refused(client: TestClient, token: str) -> None:
    assert add(client, token, "see https://example.com").status_code == 422


def test_FR_PROF_2_go_deeper_and_rename(
    client: TestClient, token: str, jobs: FakeJobs, hobby_cache: InMemoryHobbyCache, profiles: Any
) -> None:
    import asyncio

    hid = add(client, token, "Chess").json()["id"]
    (row,) = asyncio.run(profiles.hobbies(next(iter(profiles.rows.values())).user_id))

    async def seed() -> tuple[uuid.UUID, uuid.UUID]:
        l1 = await hobby_cache.put_node(HobbyNode(uuid.uuid4(), "Chess", 1, "Q718"))
        l2 = await hobby_cache.put_node(
            HobbyNode(uuid.uuid4(), "Chess openings", 2, None, "", l1.id)
        )
        await profiles.update_hobby(row.id, node_path=[row.node_path[0], l1.id], status="ready")
        far = await hobby_cache.put_node(HobbyNode(uuid.uuid4(), "Elsewhere", 2, None, "", None))
        return l2.id, far.id

    l2, far = asyncio.run(seed())
    r = client.patch(f"/v1/me/hobbies/{hid}", json={"node_id": str(l2)}, headers=bearer(token))
    assert r.status_code == 200, r.text
    assert r.json()["label"] == "Chess openings" and r.json()["status"] == "resolving"
    assert r.json()["node_path"][-1] == str(l2) and [d[2] for d in jobs.deepening] == [l2]
    bad = client.patch(f"/v1/me/hobbies/{hid}", json={"node_id": str(far)}, headers=bearer(token))
    assert bad.status_code == 422
    r = client.patch(f"/v1/me/hobbies/{hid}", json={"label": "Openings"}, headers=bearer(token))
    assert r.status_code == 200 and r.json()["label"] == "Openings"
    both = client.patch(
        f"/v1/me/hobbies/{hid}", json={"label": "x", "node_id": str(l2)}, headers=bearer(token)
    )
    assert both.status_code == 422


def test_FR_HOB_10_a_chip_pick_sends_its_item_to_the_profiler(
    client: TestClient, token: str, jobs: FakeJobs, profiles: InMemoryProfileStore
) -> None:
    r = client.post(
        "/v1/me/hobbies",
        json={"label": "Chess", "category": "games", "source": "onboarding", "qid": "Q718"},
        headers=bearer(token),
    )
    assert r.status_code == 201 and jobs.picked == ["Q718"]
    (row,) = profiles.rows.values()  # kept, should a reboot lose the job (D-128)
    assert (row.picked_qid, row.asked_for) == ("Q718", "Chess")
    bad = client.post(
        "/v1/me/hobbies",
        json={"label": "Go", "category": "games", "source": "onboarding", "qid": "Q0; drop"},
        headers=bearer(token),
    )
    assert bad.status_code == 422


def test_D_067_same_item_from_two_cards_is_one_hobby(
    client: TestClient, token: str, hobby_cache: InMemoryHobbyCache, profiles: Any
) -> None:
    import asyncio

    def pick(label: str, category: str) -> Any:
        body = {"label": label, "category": category, "qid": "Q864", "source": "onboarding"}
        return client.post("/v1/me/hobbies", json=body, headers=bearer(token))

    first = pick("Pokémon", "anime_manga")
    assert first.status_code == 201
    (row,) = asyncio.run(profiles.hobbies(next(iter(profiles.rows.values())).user_id))

    async def resolved() -> None:  # what the profiler does: the L1 node is the item Q864
        l1 = await hobby_cache.put_node(HobbyNode(uuid.uuid4(), "Pokémon", 1, "Q864"))
        await profiles.update_hobby(row.id, node_path=[row.node_path[0], l1.id], status="ready")

    asyncio.run(resolved())
    again = pick("Pokemon", "games")  # another card, another spelling, same item
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    assert len(client.get("/v1/me/hobbies", headers=bearer(token)).json()["hobbies"]) == 1


def test_D_072_hobbies_carry_their_category_labels_and_item_for_the_ui(
    client: TestClient, token: str, hobby_cache: InMemoryHobbyCache, profiles: Any
) -> None:
    import asyncio

    body = {"label": "chess", "category": "games", "qid": "Q718", "source": "onboarding"}
    assert client.post("/v1/me/hobbies", json=body, headers=bearer(token)).status_code == 201
    (new,) = client.get("/v1/me/hobbies", headers=bearer(token)).json()["hobbies"]
    assert new["category"] == "games" and new["labels"] == [] and new["qid"] is None
    # the web schema takes a string or no key: an optional field is absent, never null
    assert "description" not in new
    (row,) = asyncio.run(profiles.hobbies(next(iter(profiles.rows.values())).user_id))

    async def resolved() -> None:
        l1 = await hobby_cache.put_node(
            HobbyNode(uuid.uuid4(), "Chess", 1, "Q718", "strategy board game")
        )
        l2 = await hobby_cache.put_node(
            HobbyNode(uuid.uuid4(), "Chess openings", 2, None, "", l1.id)
        )
        await profiles.update_hobby(
            row.id, node_path=[row.node_path[0], l1.id, l2.id], status="ready"
        )

    asyncio.run(resolved())
    (h,) = client.get("/v1/me/hobbies", headers=bearer(token)).json()["hobbies"]
    assert h["category"] == "games" and h["labels"] == ["Chess", "Chess openings"]
    assert h["qid"] == "Q718" and h["description"] == "strategy board game"
    created = client.post(
        "/v1/me/hobbies", json={**body, "label": "go", "qid": None}, headers=bearer(token)
    )
    assert "description" not in created.json()


def test_FR_HOB_3_look_alikes_are_two_hobbies(
    client: TestClient, token: str, hobby_cache: InMemoryHobbyCache, profiles: Any
) -> None:
    import asyncio

    def pick(qid: str) -> Any:
        body = {"label": "Chess", "category": "games", "qid": qid, "source": "drawer"}
        return client.post("/v1/me/hobbies", json=body, headers=bearer(token))

    first = pick("Q718").json()
    (row,) = profiles.rows.values()

    async def resolved() -> None:
        l1 = await hobby_cache.put_node(HobbyNode(uuid.uuid4(), "Chess", 1, "Q718"))
        await profiles.update_hobby(row.id, node_path=[row.node_path[0], l1.id], status="ready")

    asyncio.run(resolved())
    musical = pick("Q1070890")
    assert musical.status_code == 201 and musical.json()["id"] != first["id"]
    assert pick("Q718").json()["id"] == first["id"]  # the same item is still one hobby


def test_NFR_SEC_4_search_limit_is_plain_language(
    client: TestClient, token: str, monkeypatch: Any
) -> None:
    import dataclasses

    from syncbud_api import ratelimit

    monkeypatch.setattr(ratelimit, "SEARCH", dataclasses.replace(ratelimit.SEARCH, limit=0))
    r = client.get("/v1/hobbies/search?q=a", headers=bearer(token))
    assert r.status_code == 429
    assert r.json()["detail"] == "Limit reached: 0 searches per hour. Please try again later."
