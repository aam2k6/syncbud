"""FR-ONB-3 merge on Postgres: a guest who signs in to an existing account keeps every row:
aims, concepts, items, evidence, states, uploads, hobbies, pairwise history and onboarding runs
(D-065). Run by `make test-integration`."""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from syncbud_api.db import MERGE_HOBBY_CAP, PostgresUserRepository
from syncbud_core.compiler.pipeline import Deps, compile_aim
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.profile.models import ProfileHobby, StoredChoice
from syncbud_core.profile.store import PostgresProfileStore
from syncbud_core.retrieval.embed import HashEmbedder
from syncbud_core.store import ConceptState, Item, PostgresLearningStore
from syncbud_core.testing import FakeKernels, FakeLLM, ground

URL = os.environ.get("SYNCBUD_INTEGRATION_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="SYNCBUD_INTEGRATION_DATABASE_URL not set")


async def _counts(url: str, user_id: uuid.UUID) -> dict[str, int]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as c:
            out = {}
            for t in (
                "aims",
                "items",
                "evidence",
                "concept_state",
                "uploads",
                "user_hobbies",
                "pairwise_choices",
                "onboarding_runs",
            ):
                q = text(f"SELECT count(*) FROM {t} WHERE user_id = :u")  # noqa: S608 - fixed names
                out[t] = int((await c.execute(q, {"u": user_id})).scalar_one())
            return out
    finally:
        await engine.dispose()


def _hobby(user: uuid.UUID, label: str, l1: uuid.UUID, pos: int) -> ProfileHobby:
    return ProfileHobby(
        uuid.uuid4(), user, label, [uuid.uuid4(), l1], "ready", "onboarding", position=pos
    )


async def test_FR_ONB_3_merge_keeps_all_guest_data_on_postgres() -> None:
    assert URL
    users = PostgresUserRepository.from_url(URL)
    store = PostgresLearningStore.from_url(URL)
    profiles = PostgresProfileStore.from_url(URL)
    sub = f"merge-test-{uuid.uuid4().hex}"
    try:
        # the account: signed in earlier, with 9 hobbies (one of them chess)
        first = await users.create_guest()
        account, merged = await users.link_oauth(first.id, "mock", sub)
        assert not merged and account.id == first.id and account.kind == "oauth"
        chess = uuid.uuid4()
        for i in range(MERGE_HOBBY_CAP - 1):
            label = "Chess" if i == 0 else f"Account hobby {i}"
            await profiles.add_hobby(
                _hobby(account.id, label, chess if i == 0 else uuid.uuid4(), i)
            )

        # the guest on a new device: learning data, chess again, two new hobbies, a versus
        guest = await users.create_guest()
        aim = await store.create_aim(guest.id, "Bayes", [])
        router = Router(RouterConfig(local=Provider("local", "m", hosted=False)), FakeLLM())
        res = await compile_aim(Deps(router, HashEmbedder(), ground, FakeKernels(), None), "Bayes")
        assert res.graph is not None and res.key_vector is not None
        compiled = {"graph": res.graph, "items": res.items, "aim_type": res.aim_type}
        concept = (await store.save_compiled(aim.id, compiled, res.key_vector))[0]
        item = Item(uuid.uuid4(), guest.id, concept.id, "math", 1, 0, {"x": 1})
        await store.add_item(item)
        await store.add_evidence(guest.id, concept.id, item.id, "transfer", 1.0, 3.0, False)
        await store.put_state(guest.id, concept.id, ConceptState("UNDERSTOOD", 0.9, 4, 4))
        await store.create_upload(guest.id, "notes.md", "md", b"# Priors\n")
        g_chess = _hobby(guest.id, "chess", chess, 0)
        g_new1 = _hobby(guest.id, "Knitting", uuid.uuid4(), 1)
        g_new2 = _hobby(guest.id, "Origami", uuid.uuid4(), 2)
        for h in (g_chess, g_new1, g_new2):
            await profiles.add_hobby(h)
        await profiles.add_choices(guest.id, [StoredChoice(g_new1.id, g_new2.id, "versus", 1.0)])
        before = await _counts(URL, guest.id)
        acc_before = await _counts(URL, account.id)

        merged_user, merged = await users.link_oauth(guest.id, "mock", sub)
        assert merged and merged_user.id == account.id
        assert await users.get(guest.id) is None
        assert await _counts(URL, guest.id) == dict.fromkeys(before, 0)  # nothing left behind
        after = await _counts(URL, account.id)
        assert after == {t: acc_before[t] + before[t] for t in before}  # every row kept

        # the profile: chess not doubled, Knitting fills the 10th place, Origami kept but off
        active = await profiles.hobbies(account.id)
        assert len(active) == MERGE_HOBBY_CAP
        assert [h.label for h in active].count("Chess") == 1 and active[-1].label == "Knitting"
        every = {h.id: h for h in await profiles.hobbies(account.id, include_removed=True)}
        assert every[g_chess.id].removed_at is not None
        assert every[g_new2.id].removed_at is not None
        assert len(await profiles.choices(account.id)) == 1  # pairwise history moved
        assert [a.id for a in await store.list_aims(account.id)] == [aim.id]
        assert (await store.states(account.id, [concept.id]))[concept.id].answered == 4
    finally:
        await profiles.dispose()
        await store.dispose()
        await users.dispose()


async def test_D_116_merge_keeps_two_items_with_one_name() -> None:
    assert URL
    users = PostgresUserRepository.from_url(URL)
    profiles = PostgresProfileStore.from_url(URL)
    engine = create_async_engine(URL)
    sub = f"alike-{uuid.uuid4().hex}"
    game, musical = uuid.uuid4(), uuid.uuid4()
    try:
        async with engine.begin() as c:
            for node in (game, musical):
                qid = f"Q{node.int % 10**11 + 1}"
                await c.execute(
                    text(
                        "INSERT INTO hobby_nodes (id, wikidata_qid, label, depth) "
                        "VALUES (:i, :q, 'Chess', 1)"
                    ),
                    {"i": node, "q": qid},
                )
        first = await users.create_guest()
        account, _ = await users.link_oauth(first.id, "mock", sub)
        await profiles.add_hobby(_hobby(account.id, "Chess", game, 0))
        guest = await users.create_guest()
        await profiles.add_hobby(_hobby(guest.id, "Chess", musical, 0))
        await profiles.add_hobby(_hobby(guest.id, "chess", game, 1))  # the same item: one hobby
        await users.link_oauth(guest.id, "mock", sub)
        active = await profiles.hobbies(account.id)
        assert [h.node_path[1] for h in active] == [game, musical]
    finally:
        await engine.dispose()
        await profiles.dispose()
        await users.dispose()


async def test_FR_ONB_3_failed_merge_changes_nothing() -> None:
    """The whole merge is one transaction: a guest id that is not a guest moves no rows."""
    assert URL
    users = PostgresUserRepository.from_url(URL)
    try:
        a = await users.create_guest()
        account, _ = await users.link_oauth(a.id, "mock", f"once-{uuid.uuid4().hex}")
        with pytest.raises(LookupError):
            await users.link_oauth(account.id, "mock", f"other-{uuid.uuid4().hex}")
        still = await users.get(account.id)
        assert still is not None and still.kind == "oauth"
    finally:
        await users.dispose()
