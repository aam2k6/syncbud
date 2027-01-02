"""Worked examples from traced runs (FR-LOOP-3, D-130), checked without any tracing."""

from __future__ import annotations

import ast
import copy
import json
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient
from syncbud_kernels import code_walks
from syncbud_kernels.answers import normalise
from syncbud_kernels.code_kernel import KernelError
from syncbud_kernels.main import create_app

from .conftest import TrustedSubprocessRunner
from .programs import HARD, P, spec

USABLE = {"doubled", "many_lines", "dot", "countdown"}
NONE = {"count_heads"}  # one line, one hidden loop: no good place to ask


class Probes(ast.NodeTransformer):
    """Writes `__p(line, locals())` into the program itself: after each plain statement, and at
    the top of each loop body. No tracing, so it cannot repeat a mistake of the recorder."""

    def _with(self, body: list[ast.stmt], loop: int | None = None) -> list[ast.stmt]:
        out: list[ast.stmt] = [] if loop is None else [self._probe(loop)]
        for s in body:
            out.append(self.visit(s))
            if isinstance(s, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Expr)):
                out.append(self._probe(s.lineno))
        return out

    def _probe(self, line: int) -> ast.stmt:
        return ast.parse(f"__p({line}, locals())").body[0]

    def generic_visit(self, node: ast.AST) -> ast.AST:
        for name in ("body", "orelse", "finalbody"):
            inner = getattr(node, name, None)
            if isinstance(inner, list) and inner and isinstance(inner[0], ast.stmt):
                first = node.lineno if isinstance(node, ast.For) and name == "body" else None
                setattr(node, name, self._with(inner, first))
        return node


def probe(code: str, function: str, args: list[Any]) -> tuple[dict[int, list[Any]], Any]:
    """Line -> what the names held each time that line had run; and the result."""
    seen: dict[int, list[Any]] = {}
    tree = ast.fix_missing_locations(Probes().visit(ast.parse(code)))
    ns: dict[str, Any] = {
        "__p": lambda line, names: seen.setdefault(line, []).append(copy.deepcopy(names))
    }
    exec(compile(tree, "<prog>", "exec"), ns)  # noqa: S102 - trusted programs of this folder
    return seen, ns[function](*copy.deepcopy(args))


def check_walk(name: str, w: dict[str, Any]) -> None:
    params, (first, last) = w["item"]["params"], w["steps"]
    trace, code = params["trace"], w["item"]["code"]
    seen, result = probe(code, name, params["args"])
    assert json.loads(last["value"]) == normalise(result)
    assert first["value"] != last["value"]
    stop = trace[first["upto"]]
    if "right after this line" in first["ask"]:
        var = first["ask"].split("value of ")[1].split(" right")[0]
        held = [normalise(x.get(var, "no such name")) for x in seen[stop["line"]]]
        said = re.search(r"for the (first|second|third|\d+th) time", first["say"])
        words = {"first": 1, "second": 2, "third": 3}
        nth = 1 if said is None else words.get(said[1]) or int(said[1][:-2])
        if stop["depth"] == 0 and not any(e["depth"] and e["fn"] == name for e in trace):
            assert json.loads(first["value"]) == held[nth - 1], (name, first)
        else:  # recursion: the calls end in another order than they start
            assert json.loads(first["value"]) in held
            assert ("inner call" in first["say"]) == (stop["depth"] > 0)
    else:  # an inner call, run again on its own
        inner = re.search(r"inner call \w+\((.*)\)\. That", first["say"])
        assert inner
        ns: dict[str, Any] = {}
        exec(code, ns)  # noqa: S102
        again = eval(f"{name}({inner[1]})", ns)  # noqa: S307
        assert json.loads(first["value"]) == normalise(again)
    assert len([c for c in spec(name)["cases"] if c not in params["shows"]]) >= 4  # FR-LOOP-8
    assert all(len(t) <= 280 for s in w["steps"] for t in (s["say"], s["ask"], s["why"]))


@pytest.mark.parametrize("name", sorted(set(P) - NONE))
async def test_FR_LOOP_3_code_predictions_are_what_really_happens(
    name: str, runner: TrustedSubprocessRunner
) -> None:
    for seed in range(4):
        check_walk(name, await code_walks.walk(runner, spec(name), seed))


@pytest.mark.parametrize("name", sorted(HARD))
async def test_D_130_hard_programs_get_a_true_question_or_none(
    name: str, runner: TrustedSubprocessRunner
) -> None:
    for seed in range(3):
        try:
            w = await code_walks.walk(runner, spec(name), seed)
        except KernelError as exc:
            assert str(exc) == "no example"
            assert name not in USABLE
            continue
        # "average" only on lists whose mean is a whole number
        assert name in USABLE or name == "average", w["steps"]
        check_walk(name, w)
        if name == "dot":
            a, b = w["item"]["params"]["args"]
            assert len(a) == len(b)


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


BOX = """
class Box:
    def __init__(self, v):
        self.v = v
    def twice(self):
        return self.v * 2

def total(a, b):
    return Box(a).twice() + Box(b).twice()
"""
FILLS = """
def put(out, x):
    out.append(x)

def total(a, b):
    put([], a)
    put([], b)
    return a + b
"""


@pytest.mark.parametrize("code", [BOX, FILLS])
async def test_D_130_no_memory_addresses_and_no_question_about_nothing(
    runner: TrustedSubprocessRunner, code: str
) -> None:
    s = spec("dot") | {
        "function_name": "total",
        "signature": "total(a: int, b: int) -> int",
        "reference_impl": code,
        "cases": [[k, k + 2] for k in range(1, 9)],
    }
    try:
        w = await code_walks.walk(runner, s, 1)
    except KernelError:
        return
    assert " at 0x" not in json.dumps(w)
    assert all(step["value"] != "null" for step in w["steps"] if step["ask"])
