"""Worked examples from traced runs (FR-LOOP-3, D-130), checked with a second, separate tracer."""

from __future__ import annotations

import copy
import json
import sys
from typing import Any

import pytest
from fastapi.testclient import TestClient
from syncbud_kernels import code_walks
from syncbud_kernels.answers import normalise
from syncbud_kernels.code_kernel import KernelError
from syncbud_kernels.main import create_app

from .conftest import TrustedSubprocessRunner
from .programs import P, spec

NONE = {"count_heads"}  # one line, one hidden loop: no good place to ask


def replay(code: str, function: str, args: list[Any]) -> tuple[list[dict[str, Any]], Any]:
    """Events with the real frame object: what a name holds at the next event of the same frame."""
    events: list[dict[str, Any]] = []

    def tracer(frame: Any, event: str, arg: Any) -> Any:
        if frame.f_code.co_filename != "<prog>":
            return None
        events.append(
            {
                "frame": frame,
                "event": event,
                "gives": arg,
                "at": copy.deepcopy(dict(frame.f_locals)),
            }
        )
        return tracer

    ns: dict[str, Any] = {}
    exec(compile(code, "<prog>", "exec"), ns)  # noqa: S102 - trusted programs of this folder
    sys.settrace(tracer)
    try:
        result = ns[function](*copy.deepcopy(args))
    finally:
        sys.settrace(None)
    return events, result


@pytest.mark.parametrize("name", sorted(set(P) - NONE))
async def test_FR_LOOP_3_code_predictions_are_what_really_happens(
    name: str, runner: TrustedSubprocessRunner
) -> None:
    for seed in range(4):
        w = await code_walks.walk(runner, spec(name), seed)
        params, (first, last) = w["item"]["params"], w["steps"]
        events, result = replay(w["item"]["code"], name, params["args"])
        assert len(events) == len(params["trace"])
        assert json.loads(last["value"]) == normalise(result)
        i = first["upto"]
        if "right after this line" in first["ask"]:
            var = first["ask"].split("value of ")[1].split(" right")[0]
            after = next(e for e in events[i + 1 :] if e["frame"] is events[i]["frame"])
            assert json.loads(first["value"]) == normalise(after["at"][var])
            assert events[i]["at"].get(var) != after["at"][var]
        else:
            assert json.loads(first["value"]) == normalise(events[i]["gives"])
        # FR-LOOP-8: four inputs the example does not show stay for the questions
        assert len([c for c in P[name][1] if c not in params["shows"]]) >= 4
        assert all(len(t) <= 280 for s in w["steps"] for t in (s["say"], s["ask"], s["why"]))


async def test_D_130_no_example_rather_than_a_poor_one(runner: TrustedSubprocessRunner) -> None:
    with pytest.raises(KernelError, match="no example"):
        await code_walks.walk(runner, spec("count_heads"), 1)
    asked = P["total"][1][:1]  # four unseen inputs stay: a nearby, shorter one is shown
    w = await code_walks.walk(runner, spec("total"), 1, asked)
    assert w["item"]["params"]["args"] not in P["total"][1] and not w["item"]["params"]["shows"]
    asked = P["total"][1][:2]  # only three would stay for the questions
    with pytest.raises(KernelError, match="no example"):
        await code_walks.walk(runner, spec("total"), 1, asked)


async def test_D_130_a_run_that_was_cut_off_is_not_used(runner: TrustedSubprocessRunner) -> None:
    s = spec("total") | {"cases": [[list(range(150 + k))] for k in range(6)]}
    with pytest.raises(KernelError, match="no example"):
        await code_walks.walk(runner, s, 1)


def test_D_130_runner_api(runner: TrustedSubprocessRunner) -> None:
    http = TestClient(create_app(runner))

    def run(kernel: str, op: str, payload: dict[str, Any]) -> Any:
        return http.post("/run", json={"kernel": kernel, "op": op, "payload": payload})

    maths = run("math", "walk", {"family": "stats.mean", "seed": 3}).json()
    step = next(s for s in maths["steps"] if s["ask"])
    ok = run("math", "check_step", {"step": step, "answer": step["value"]})
    assert ok.json() == {"correct": True}
    assert run("math", "check_step", {"step": step, "answer": "many"}).status_code == 400
    code = run("code", "walk", {"spec": spec("fib"), "seed": 1}).json()
    last = code["steps"][-1]
    assert run("code", "check_step", {"step": last, "answer": last["value"]}).json()["correct"]
    assert run("code", "walk", {"spec": spec("count_heads"), "seed": 1}).status_code == 422
    assert run("math", "walk", {"family": "nope"}).status_code == 422
