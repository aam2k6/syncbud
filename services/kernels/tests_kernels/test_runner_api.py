from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from syncbud_kernels.main import create_app


def test_FR_KER_1_math_over_http(runner: Any) -> None:
    client = TestClient(create_app(runner))
    item = client.post(
        "/run",
        json={"kernel": "math", "op": "generate", "payload": {"family": "stats.mean", "seed": 1}},
    ).json()
    expected = client.post(
        "/run", json={"kernel": "math", "op": "solve", "payload": {"item": item}}
    ).json()["expected"]
    verdict = client.post(
        "/run",
        json={"kernel": "math", "op": "check", "payload": {"item": item, "answer": expected}},
    ).json()
    assert verdict["correct"] is True


def test_FR_KER_1_code_over_http(runner: Any, bsearch_spec: dict[str, Any]) -> None:
    client = TestClient(create_app(runner))
    item = client.post(
        "/run",
        json={"kernel": "code", "op": "generate", "payload": {"spec": bsearch_spec, "seed": 2}},
    ).json()
    assert "expected" not in item and item["kernel"] == "code"
    verdict = client.post(
        "/run", json={"kernel": "code", "op": "check", "payload": {"item": item, "answer": "[99]"}}
    ).json()
    assert verdict["correct"] is False
    unread = client.post(  # D-103: not a value, so not a wrong answer
        "/run", json={"kernel": "code", "op": "check", "payload": {"item": item, "answer": "nope"}}
    )
    assert unread.status_code == 400 and "Type a value" in unread.json()["detail"]
    raises = client.post(
        "/run",
        json={"kernel": "code", "op": "check", "payload": {"item": item, "answer": "raises X"}},
    )
    assert raises.json()["correct"] is False


def test_bad_payloads_are_422(runner: Any) -> None:
    client = TestClient(create_app(runner))
    r = client.post(
        "/run", json={"kernel": "math", "op": "generate", "payload": {"family": "prob.magic"}}
    )
    assert r.status_code == 422
    r = client.post("/run", json={"kernel": "shell", "op": "generate", "payload": {}})
    assert r.status_code == 422


def test_D_102_inputs_already_asked_reach_the_code_kernel(
    runner: Any, bsearch_spec: dict[str, Any]
) -> None:
    client = TestClient(create_app(runner))
    asked: list[Any] = []
    for _ in range(4):  # one seed: only `asked` can move it on
        payload = {"spec": bsearch_spec, "seed": 2, "asked": asked}
        item = client.post("/run", json={"kernel": "code", "op": "generate", "payload": payload})
        args = item.json()["params"]["args"]
        assert args not in asked
        asked.append(args)
