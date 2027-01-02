from __future__ import annotations

import dataclasses
import json
import uuid
from typing import Any

import fakeredis
import pytest
from fastapi.testclient import TestClient
from syncbud_api.main import create_app
from syncbud_api.settings import Settings
from syncbud_core import teach
from syncbud_core.compiler.pipeline import Deps, compile_aim
from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.retrieval.embed import HashEmbedder
from syncbud_core.store import InMemoryLearningStore
from syncbud_core.testing import FakeKernels, FakeLLM, ground
from syncbud_kernels import math_kernel

from .conftest import FakeJobs


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def compile_now(store: InMemoryLearningStore, aim_id: uuid.UUID) -> None:
    """What the worker does, in-process (worker tests cover the job itself)."""
    aim = await store.get_aim(aim_id)
    assert aim is not None
    router = Router(
        RouterConfig(local=Provider("local", "ollama_chat/test", hosted=False)), FakeLLM()
    )
    res = await compile_aim(
        Deps(router, HashEmbedder(), ground, FakeKernels(), store), aim.text, aim.upload_ids
    )
    assert res.graph is not None
    await store.save_compiled(
        aim.id, {"graph": res.graph, "items": res.items, "aim_type": res.aim_type}, None
    )


def wire_errors(schema: str, body: dict[str, Any]) -> list[str]:
    """What the web client's zod gate would reject: the response against its JSON Schema."""
    from importlib.resources import files

    from jsonschema import Draft202012Validator
    from referencing import Registry, Resource

    root = files("syncbud_schemas").joinpath("schema_json")
    docs: list[dict[str, Any]] = []
    todo = [root]
    while todo:
        for f in todo.pop().iterdir():
            if f.is_dir():
                todo.append(f)
            elif f.name.endswith(".json"):
                docs.append(json.loads(f.read_text()))
    reg = Registry().with_resources(
        (d["$id"], Resource.from_contents(d)) for d in docs if "$id" in d
    )
    v = Draft202012Validator(json.loads(root.joinpath(schema).read_text()), registry=reg)
    return [f"{list(e.absolute_path)}: {e.message[:120]}" for e in v.iter_errors(body)]


def questions(client: TestClient, token: str, start: str) -> dict[str, Any]:
    """Open a concept and press "Let me try" when it starts with a worked example."""
    view: dict[str, Any] = client.post(start, headers=auth(token)).json()
    assert wire_errors("api/ConceptView.json", view) == []
    if view["stage"] == "TEACH":
        body = {
            "surface_id": view["surface_id"],
            "component_id": "root",
            "name": "let_me_try",
            "item_id": view["teach"]["lesson_id"],
            "answer": "",
        }
        out = client.post("/v1/actions", json=body, headers=auth(token)).json()
        assert wire_errors("api/ActionResult.json", out) == [] and out["verdict"] is None
        view = out["concept"]
    return view


def item_card(view: dict[str, Any]) -> dict[str, Any]:
    for msg in view["a2ui"]:
        comps = msg.get("updateComponents", {}).get("components", [])
        for c in comps:
            if (
                c["component"] == "ScenarioCard"
                and msg["updateComponents"]["surfaceId"] == view["surface_id"]
            ):
                card: dict[str, Any] = c
                return card
    raise AssertionError("no current item card")


@pytest.fixture
def ready_aim(
    client: TestClient, token: str, store: InMemoryLearningStore, jobs: FakeJobs
) -> dict[str, Any]:
    r = client.post(
        "/v1/aims", json={"text": "  Understand   Bayes' theorem "}, headers=auth(token)
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["status"] == "queued" and body["text"] == "Understand Bayes' theorem"
    assert jobs.compiled == [uuid.UUID(body["aim_id"])]
    assert client.portal is not None
    client.portal.call(compile_now, store, uuid.UUID(body["aim_id"]))
    out: dict[str, Any] = body
    return out


def test_FR_AIM_7_map_lists_concepts_states_and_sources(
    client: TestClient, token: str, ready_aim: dict[str, Any]
) -> None:
    m = client.get(f"/v1/aims/{ready_aim['aim_id']}/map", headers=auth(token)).json()
    assert wire_errors("api/AimMap.json", m) == []  # optional A2UI fields absent, never null
    assert m["aim"]["status"] == "ready" and m["aim"]["concept_count"] == 6
    states = {c["node_id"]: c["state"] for c in m["concepts"]}
    assert states["c0"] == "available" and states["c1"] == "locked"
    assert m["start_concept_id"] == m["concepts"][0]["concept_id"]
    assert m["sources"][0]["kind"] == "wikipedia"
    graph = m["a2ui"][1]["updateComponents"]["components"][0]
    assert (
        graph["component"] == "ConceptGraph"
        and len(graph["nodes"]) == 6
        and graph["selected"] == "c0"
    )
    aims = client.get("/v1/aims", headers=auth(token)).json()["aims"]
    assert [a["aim_id"] for a in aims] == [ready_aim["aim_id"]]


def test_FR_KER_1_math_concept_loop_reaches_understood(
    client: TestClient, token: str, ready_aim: dict[str, Any], store: InMemoryLearningStore
) -> None:
    m = client.get(f"/v1/aims/{ready_aim['aim_id']}/map", headers=auth(token)).json()
    c4 = next(c for c in m["concepts"] if c["node_id"] == "c4")
    view = questions(client, token, f"/v1/concepts/{c4['concept_id']}/start")
    assert wire_errors("api/ConceptView.json", view) == []
    assert view["stage"] == "TRANSFER" and view["oracle"] == "math" and view["relations"]
    for n in range(4):
        card = item_card(view)
        assert card["answer"]["kind"] in {"rational", "integer"} and card["judged"] is False
        item = store.items[uuid.UUID(card["item_id"])]
        answer = math_kernel.solve(item.payload)
        body = {
            "surface_id": view["surface_id"],
            "component_id": "root",
            "name": "submit_answer",
            "item_id": card["item_id"],
            "answer": str(answer),
        }
        res = client.post("/v1/actions", json=body, headers=auth(token)).json()
        assert wire_errors("api/ActionResult.json", res) == []
        assert res["verdict"]["correct"] is True and res["verdict"]["judged"] is False
        view = res["concept"]
        answered = [
            m
            for m in view["a2ui"]
            if m.get("updateComponents", {}).get("surfaceId")
            == f"item_{uuid.UUID(card['item_id']).hex}"
        ]
        assert (
            answered
            and answered[0]["updateComponents"]["components"][0]["feedback"]["correct"] is True
        )
        assert view["progress"]["answered"] == n + 1
    assert view["stage"] == "UNDERSTOOD" and view["score"] == 1.0
    m2 = client.get(f"/v1/aims/{ready_aim['aim_id']}/map", headers=auth(token)).json()
    states = {c["node_id"]: c["state"] for c in m2["concepts"]}
    assert states["c4"] == "understood" and states["c5"] == "available"
    # the answer key never reaches the browser
    assert "expected" not in json.dumps(
        item_card(
            client.post(
                f"/v1/concepts/{m2['concepts'][0]['concept_id']}/start", headers=auth(token)
            ).json()
        )
    )


def test_FR_LOOP_3_the_worked_example_over_the_api(
    client: TestClient, token: str, ready_aim: dict[str, Any], store: InMemoryLearningStore
) -> None:
    m = client.get(f"/v1/aims/{ready_aim['aim_id']}/map", headers=auth(token)).json()
    c4 = next(c for c in m["concepts"] if c["node_id"] == "c4")
    view = client.post(f"/v1/concepts/{c4['concept_id']}/start", headers=auth(token)).json()
    assert view["stage"] == "TEACH" and wire_errors("api/ConceptView.json", view) == []
    (lesson,) = store.lesson_rows.values()

    def act(name: str, answer: str, component: str = "") -> Any:
        body = {
            "surface_id": view["surface_id"],
            "component_id": component or teach.ask_id(teach.open_step(lesson) or 0),
            "name": name,
            "item_id": view["teach"]["lesson_id"],
            "answer": answer,
        }
        return client.post("/v1/actions", json=body, headers=auth(token))

    assert act("predict", "three").status_code == 422  # asked again
    right = next(s["value"] for s in lesson.payload["steps"] if s["ask"])
    first = teach.ask_id(teach.open_step(lesson) or 0)
    out = act("predict", right).json()
    assert wire_errors("api/ActionResult.json", out) == [] and out["verdict"]["correct"]
    late = act("predict", right, first).json()  # sent twice: the next step stays open
    assert late["verdict"] is None and not late["concept"]["teach"]["done"]
    out = act("show_me", "").json()
    assert out["concept"]["teach"]["done"] and out["concept"]["teach"]["readiness"] < 0.7


def test_FR_KER_5_rubric_items_are_judged_and_weighted_less(
    client: TestClient, token: str, ready_aim: dict[str, Any], store: InMemoryLearningStore
) -> None:
    m = client.get(f"/v1/aims/{ready_aim['aim_id']}/map", headers=auth(token)).json()
    c1 = next(c for c in m["concepts"] if c["node_id"] == "c1")
    view = client.post(f"/v1/concepts/{c1['concept_id']}/start", headers=auth(token)).json()
    card = item_card(view)
    assert card["answer"]["kind"] == "choice" and card["judged"] is True
    body = {
        "surface_id": view["surface_id"],
        "component_id": "root",
        "name": "submit_answer",
        "item_id": card["item_id"],
        "answer": "o9",
    }
    res = client.post("/v1/actions", json=body, headers=auth(token)).json()
    assert res["verdict"]["correct"] is False and res["verdict"]["judged"] is True
    assert store.evidence_rows[-1][1].weight == 1.5
    again = client.post("/v1/actions", json=body, headers=auth(token)).json()
    assert "already answered" in again["verdict"]["explanation"]
    skip = {**body, "item_id": item_card(res["concept"])["item_id"], "name": "skip"}
    assert (
        client.post("/v1/actions", json=skip, headers=auth(token)).json()["verdict"]["explanation"]
        == "Skipped."
    )


def test_FR_KER_2_code_concept_items_come_from_the_kernel(
    client: TestClient, token: str, ready_aim: dict[str, Any]
) -> None:
    m = client.get(f"/v1/aims/{ready_aim['aim_id']}/map", headers=auth(token)).json()
    c0 = next(c for c in m["concepts"] if c["node_id"] == "c0")
    assert c0["oracle"] == "code"
    view = questions(client, token, f"/v1/concepts/{c0['concept_id']}/start")
    comps = next(
        m["updateComponents"]["components"] for m in view["a2ui"] if "updateComponents" in m
    )
    assert {c["component"] for c in comps} >= {"ScenarioCard", "CodeBlock"}


def test_other_users_get_404(client: TestClient, token: str, ready_aim: dict[str, Any]) -> None:
    other = client.post("/v1/sessions").json()["token"]
    m = client.get(f"/v1/aims/{ready_aim['aim_id']}/map", headers=auth(token)).json()
    cid = m["concepts"][0]["concept_id"]
    assert client.get(f"/v1/aims/{ready_aim['aim_id']}/map", headers=auth(other)).status_code == 404
    assert client.get(f"/v1/aims/{ready_aim['aim_id']}", headers=auth(other)).status_code == 404
    assert client.post(f"/v1/concepts/{cid}/start", headers=auth(other)).status_code == 404
    view = questions(client, token, f"/v1/concepts/{cid}/start")
    body = {
        "surface_id": view["surface_id"],
        "component_id": "root",
        "name": "skip",
        "item_id": item_card(view)["item_id"],
        "answer": "",
    }
    assert client.post("/v1/actions", json=body, headers=auth(other)).status_code == 404
    assert (
        client.post(
            "/v1/actions", json={**body, "item_id": "nope"}, headers=auth(token)
        ).status_code
        == 404
    )
    assert client.get("/v1/aims", headers=auth(other)).json()["aims"] == []


def test_aims_need_auth_and_valid_text(client: TestClient, token: str) -> None:
    assert client.post("/v1/aims", json={"text": "Bayes"}).status_code == 401
    assert client.post("/v1/aims", json={"text": "ab"}, headers=auth(token)).status_code == 422
    assert client.post("/v1/aims", json={"text": "   x   "}, headers=auth(token)).status_code == 422
    fake = str(uuid.uuid4())
    assert (
        client.post(
            "/v1/aims", json={"text": "Bayes", "upload_ids": [fake]}, headers=auth(token)
        ).status_code
        == 404
    )


def test_NFR_SEC_4_aims_are_rate_limited(client: TestClient, token: str) -> None:
    codes = [
        client.post("/v1/aims", json={"text": f"Topic {i}"}, headers=auth(token)).status_code
        for i in range(21)
    ]
    assert codes[:20] == [202] * 20 and codes[20] == 429
    other = client.post("/v1/sessions").json()["token"]  # same IP: the per-IP limit applies too
    r = client.post("/v1/aims", json={"text": "Another"}, headers=auth(other))
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0


def test_FR_AIM_1_uploads(client: TestClient, token: str) -> None:
    ok = client.post(
        "/v1/uploads?filename=../notes.md", content=b"# Priors\nA prior.\n", headers=auth(token)
    )
    assert (
        ok.status_code == 201 and ok.json()["kind"] == "md" and ok.json()["filename"] == "notes.md"
    )
    up = ok.json()["upload_id"]
    r = client.post(
        "/v1/aims", json={"text": "Bayes priors", "upload_ids": [up]}, headers=auth(token)
    )
    assert r.status_code == 202
    bad = client.post(
        "/v1/uploads?filename=x.pdf", content=b"MZ\x00\x01binary", headers=auth(token)
    )
    assert bad.status_code == 422 and "Only PDF" in bad.json()["detail"]
    big = client.post(
        "/v1/uploads?filename=big.txt", content=b"x" * (10 * 1024 * 1024 + 1), headers=auth(token)
    )
    assert big.status_code == 413
    other = client.post("/v1/sessions").json()["token"]
    assert (
        client.post(
            "/v1/aims", json={"text": "Bayes", "upload_ids": [up]}, headers=auth(other)
        ).status_code
        == 404
    )


def test_stream_forwards_compile_progress(
    client: TestClient, token: str, redis_sync: fakeredis.FakeRedis
) -> None:
    ticket = client.post("/v1/stream-tickets", headers=auth(token)).json()["ticket"]
    me = client.get("/v1/me", headers=auth(token)).json()
    from syncbud_core.events import compile_progress, user_channel

    with client.stream("GET", f"/v1/stream?ticket={ticket}") as resp:
        lines = resp.iter_lines()
        first = next(line for line in lines if line.startswith("data:"))
        assert "syncbud.stream_ready" in first
        redis_sync.publish(
            user_channel(me["user_id"]), compile_progress(uuid.uuid4(), "candidates", "Drafting", 0)
        )
        nxt = next(line for line in lines if line.startswith("data:"))
    assert "syncbud.compile_progress" in nxt and "candidates" in nxt


# ---- D-018: the e2e answer-key route exists only when enabled outside production ----


def make(settings: Settings, store: InMemoryLearningStore, users: Any) -> TestClient:
    app = create_app(
        settings,
        users=users,
        redis=fakeredis.FakeAsyncRedis(),
        store=store,
        kernels=FakeKernels(),
        jobs=FakeJobs(),
        stream_once=True,
    )
    return TestClient(app)


def test_answer_key_route_is_absent_by_default(
    client: TestClient, token: str, ready_aim: dict[str, Any]
) -> None:
    import uuid

    r = client.get(f"/v1/test/answer/{uuid.uuid4()}", headers=auth(token))
    assert r.status_code == 404 and r.json()["detail"] == "Not Found"


def test_answer_key_refused_in_production(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, store: InMemoryLearningStore, users: Any
) -> None:
    monkeypatch.setenv("SYNCBUD_E2E_ANSWER_KEY", "1")
    with pytest.raises(RuntimeError, match="only allowed"):
        make(dataclasses.replace(settings, env="prod"), store, users)


def test_answer_key_comes_from_the_kernel_and_is_owner_only(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    token: str,
    ready_aim: dict[str, Any],
    settings: Settings,
    store: InMemoryLearningStore,
    users: Any,
) -> None:
    monkeypatch.setenv("SYNCBUD_E2E_ANSWER_KEY", "1")
    m = client.get(f"/v1/aims/{ready_aim['aim_id']}/map", headers=auth(token)).json()
    c4 = next(c for c in m["concepts"] if c["node_id"] == "c4")
    view = questions(client, token, f"/v1/concepts/{c4['concept_id']}/start")
    item_id = item_card(view)["item_id"]
    with make(settings, store, users) as c:
        key = c.get(f"/v1/test/answer/{item_id}", headers=auth(token)).json()["answer"]
        other = c.post("/v1/sessions").json()["token"]
        assert c.get(f"/v1/test/answer/{item_id}", headers=auth(other)).status_code == 404
        body = {
            "surface_id": view["surface_id"],
            "component_id": "root",
            "name": "submit_answer",
            "item_id": item_id,
            "answer": key,
        }
        res = c.post("/v1/actions", json=body, headers=auth(token)).json()
    assert res["verdict"]["correct"] is True


def test_D_036_preparing_concepts_show_on_the_map_and_cannot_be_opened(
    client: TestClient, token: str, ready_aim: dict[str, Any], store: InMemoryLearningStore
) -> None:
    aim_id = uuid.UUID(ready_aim["aim_id"])
    a = store.aims[aim_id]
    a.status, a.message = "partial", "1 of 6 concepts are still being prepared."
    rows = {c.node_id: c for c in store.concept_rows.values() if c.aim_id == aim_id}
    rows["c0"].preparing = True  # the first concept: start must move past it
    m = client.get(f"/v1/aims/{aim_id}/map", headers=auth(token)).json()
    assert wire_errors("api/AimMap.json", m) == []
    assert m["aim"]["status"] == "partial" and m["aim"]["message"].startswith("1 of 6")
    states = {c["node_id"]: c["state"] for c in m["concepts"]}
    assert states["c0"] == "preparing"
    assert m["start_concept_id"] != str(rows["c0"].id)
    graph = m["a2ui"][1]["updateComponents"]["components"][0]
    assert {n["id"]: n["state"] for n in graph["nodes"]}["c0"] == "pending"
    for r in (
        client.get(f"/v1/concepts/{rows['c0'].id}", headers=auth(token)),
        client.post(f"/v1/concepts/{rows['c0'].id}/start", headers=auth(token)),
    ):
        assert r.status_code == 409 and "still being prepared" in r.json()["detail"]
    # once the fill saves it, it opens normally
    assert client.portal is not None
    entry = {
        "node_id": "c0",
        "relations": [{"id": "c0r1", "subject": "A", "relation": "is", "object": "B", "order": 1}],
        "essential_relation_ids": ["c0r1"],
        "oracle_binding": {"kind": "rubric", "kernel_id": None},
        "kernel_task": {"kind": "rubric", "rubric": ["Explains A"]},
    }
    assert client.portal.call(store.fill_concepts, aim_id, {"c0": entry}, {}) == (0, 6)
    assert client.get(f"/v1/concepts/{rows['c0'].id}", headers=auth(token)).status_code == 200
    m = client.get(f"/v1/aims/{aim_id}/map", headers=auth(token)).json()
    assert m["aim"]["status"] == "ready" and m["aim"].get("message") is None


def test_D_036_test_route_marks_a_concept_preparing_owner_only(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    token: str,
    ready_aim: dict[str, Any],
    settings: Settings,
    store: InMemoryLearningStore,
    users: Any,
) -> None:
    assert client.post(f"/v1/test/concepts/{uuid.uuid4()}/preparing").status_code in (401, 404)
    monkeypatch.setenv("SYNCBUD_E2E_ANSWER_KEY", "1")
    m = client.get(f"/v1/aims/{ready_aim['aim_id']}/map", headers=auth(token)).json()
    cid = m["concepts"][1]["concept_id"]
    with make(settings, store, users) as c:
        other = c.post("/v1/sessions").json()["token"]
        assert c.post(f"/v1/test/concepts/{cid}/preparing", headers=auth(other)).status_code == 404
        assert c.post(f"/v1/test/concepts/{cid}/preparing", headers=auth(token)).status_code == 204
        m = c.get(f"/v1/aims/{ready_aim['aim_id']}/map", headers=auth(token)).json()
    assert m["aim"]["status"] == "partial"
    assert m["aim"]["message"] == "1 of 6 concepts are still being prepared."
    assert m["concepts"][1]["state"] == "preparing"


def test_D_102_a_checker_that_is_down_is_503_not_500(
    client: TestClient, token: str, store: InMemoryLearningStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from syncbud_core.compiler.kernels import KernelUnavailableError

    aim_id = client.post("/v1/aims", json={"text": "Bayes"}, headers=auth(token)).json()["aim_id"]
    assert client.portal is not None
    client.portal.call(compile_now, store, uuid.UUID(aim_id))
    concepts = client.get(f"/v1/aims/{aim_id}/map", headers=auth(token)).json()["concepts"]
    maths = next(c for c in store.concept_rows.values() if c.oracle == "math")
    assert str(maths.id) in [c["concept_id"] for c in concepts]

    async def down(*_: Any, **__: Any) -> dict[str, Any]:
        raise KernelUnavailableError("ConnectError")

    monkeypatch.setattr(FakeKernels, "run", down)
    r = client.post(f"/v1/concepts/{maths.id}/start", headers=auth(token))
    assert r.status_code == 503 and "try again" in r.json()["detail"]


def test_D_102_a_small_clock_step_does_not_refuse_a_token() -> None:
    import time

    import jwt
    from syncbud_api.auth import issue_token, verify_token

    user, secret = uuid.uuid4(), "s" * 40
    token = issue_token(user, secret, 30).token
    claims = jwt.decode(token, options={"verify_signature": False})
    for ahead, ok in ((30, True), (600, False)):
        t = jwt.encode({**claims, "iat": int(time.time()) + ahead}, secret, algorithm="HS256")
        if ok:
            assert verify_token(t, secret)[0] == user
        else:
            with pytest.raises(jwt.InvalidTokenError):
                verify_token(t, secret)


def test_D_103_an_unreadable_answer_gets_a_hint_not_a_mark(
    client: TestClient, token: str, store: InMemoryLearningStore
) -> None:
    aim_id = client.post("/v1/aims", json={"text": "Bayes"}, headers=auth(token)).json()["aim_id"]
    assert client.portal is not None
    client.portal.call(compile_now, store, uuid.UUID(aim_id))
    maths = next(c for c in store.concept_rows.values() if c.oracle == "math")
    view = questions(client, token, f"/v1/concepts/{maths.id}/start")
    card = item_card(view)
    body = {
        "surface_id": view["surface_id"],
        "component_id": "root",
        "name": "submit_answer",
        "item_id": card["item_id"],
        "answer": "abc",
    }
    r = client.post("/v1/actions", json=body, headers=auth(token))
    assert r.status_code == 422 and r.json()["detail"].startswith("Type a")
    after = client.get(f"/v1/concepts/{maths.id}", headers=auth(token)).json()
    assert after["surface_id"] == view["surface_id"] and after["progress"]["answered"] == 0
