"""One scripted profile session, shared by the unit test (in-memory store) and the
integration test (Postgres), so both stores are held to the same behaviour."""

from __future__ import annotations

import uuid

from .service import MAX_ACTIVE, ProfileFullError, ProfileService, profile_hash
from .store import ProfileStore


async def run(store: ProfileStore, user_id: uuid.UUID) -> None:
    svc = ProfileService(store)
    root = uuid.uuid4()
    a = await svc.add(user_id, "Chess", [root, uuid.uuid4()], "onboarding")
    b = await svc.add(user_id, "  Knitting ", [root, uuid.uuid4()], "onboarding")
    c = await svc.add(user_id, "Jazz", [root], "drawer", status="not_found")
    assert b.label == "Knitting" and [h.position for h in (a, b, c)] == [0, 1, 2]
    again = await svc.add(user_id, "chess", [root, uuid.uuid4()], "drawer")
    assert again.id == a.id  # the same hobby is not added twice
    # FR-INT-5: path, weight, status, source and timestamps are stored
    rows = await svc.active(user_id)
    assert [(h.label, h.status, h.source, h.weight) for h in rows] == [
        ("Chess", "resolving", "onboarding", 1.0),
        ("Knitting", "resolving", "onboarding", 1.0),
        ("Jazz", "not_found", "drawer", 1.0),
    ]
    assert all(h.created_at and h.updated_at and len(h.node_path) >= 1 for h in rows)
    h0 = profile_hash(rows)
    # FR-INT-8: versus, reorder (adjacent swaps) and override move the weights
    await svc.versus(user_id, b.id, a.id)
    assert await svc.reorder(user_id, [b.id, a.id, c.id]) == 1
    await svc.override(user_id, c.id, a.id)
    w = {h.label: h.weight for h in await svc.active(user_id)}
    assert w["Knitting"] > w["Jazz"] > w["Chess"], w
    assert [h.label for h in await svc.active(user_id)] == ["Knitting", "Chess", "Jazz"]
    assert len(await store.choices(user_id)) == 3
    # soft delete keeps history; purge removes the hobby's choices
    await svc.remove(user_id, c.id)
    assert len(await store.choices(user_id)) == 3
    assert [h.label for h in await store.hobbies(user_id, include_removed=True)][-1] == "Jazz"
    await svc.remove(user_id, a.id, purge=True)
    assert await store.choices(user_id) == []  # every remaining choice involved Chess
    left = await svc.active(user_id)
    assert [h.label for h in left] == ["Knitting"] and left[0].weight == 1.0
    assert profile_hash(left) != h0
    # cap: at most MAX_ACTIVE active hobbies
    for i in range(MAX_ACTIVE - 1):
        await svc.add(user_id, f"Hobby {i}", [root], "drawer")
    try:
        await svc.add(user_id, "One too many", [root], "drawer")
    except ProfileFullError:
        pass
    else:
        raise AssertionError("an 11th active hobby was accepted")
