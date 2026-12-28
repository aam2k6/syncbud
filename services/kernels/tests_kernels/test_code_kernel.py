from __future__ import annotations

import asyncio
from typing import Any

import pytest
from syncbud_kernels import code_kernel
from syncbud_kernels.answers import AnswerError
from syncbud_kernels.code_kernel import KernelError
from syncbud_kernels.sandbox import Limits
from syncbud_schemas.kernels.KernelItem import KernelItem

BSEARCH = """def binary_search(xs, target):
    lo, hi = 0, len(xs) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if xs[mid] == target:
            return mid
        if xs[mid] < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1
"""
LINEAR = """def binary_search(xs, target):
    for i, x in enumerate(xs):
        if x == target:
            return i
    return -1
"""
CASES: list[list[Any]] = [
    [[1, 3, 5], 3],
    [[1, 3, 5], 4],
    [[], 1],
    [[2], 2],
    [[1, 2, 3, 4, 5, 6], 6],
]
SPEC: dict[str, Any] = {
    "function_name": "binary_search",
    "signature": "binary_search(xs: list[int], target: int) -> int",
    "description": "Index of target or -1",
    "reference_impl": BSEARCH,
    "cases": CASES,
    "property_checks": [],
}


async def test_FR_KER_2_execute_returns_values(runner: Any) -> None:
    out = await code_kernel.execute(runner, BSEARCH, "binary_search", CASES)
    assert [r["value"] for r in out["results"]] == [1, -1, -1, 0, 5]


async def test_FR_KER_2_trace_events(runner: Any) -> None:
    out = await code_kernel.execute(runner, BSEARCH, "binary_search", [CASES[0]], trace=True)
    events = [s["event"] for s in out["trace"]]
    assert events[0] == "call" and events[-1] == "return" and "line" in events
    assert len(out["trace"]) <= code_kernel.MAX_STEPS
    assert any(v["name"] == "mid" for s in out["trace"] for v in s["vars"])


async def test_FR_KER_6_differential_accepts_agreement(runner: Any) -> None:
    res = await code_kernel.differential(
        runner,
        BSEARCH,
        LINEAR,
        "binary_search",
        SPEC["signature"],
        CASES,
        ["result == -1 or xs[result] == target"],
    )
    assert res["agree"], res


async def test_FR_KER_6_differential_rejects_disagreement(runner: Any) -> None:
    wrong = LINEAR.replace("return i", "return i + 1")
    res = await code_kernel.differential(
        runner, BSEARCH, wrong, "binary_search", SPEC["signature"], CASES, []
    )
    assert not res["agree"] and "disagrees" in res["reason"]


async def test_FR_KER_6_differential_rejects_failed_property(runner: Any) -> None:
    res = await code_kernel.differential(
        runner, BSEARCH, LINEAR, "binary_search", SPEC["signature"], CASES, ["result >= 0"]
    )
    assert not res["agree"] and "property" in res["reason"]


async def test_FR_KER_6_needs_five_cases(runner: Any) -> None:
    res = await code_kernel.differential(
        runner, BSEARCH, LINEAR, "binary_search", SPEC["signature"], CASES[:4], []
    )
    assert not res["agree"]


async def test_FR_KER_2_syntax_errors_are_kernel_errors(runner: Any) -> None:
    with pytest.raises(KernelError):
        await code_kernel.execute(runner, "def f(:\n", "f", [[]])


async def test_FR_KER_2_runaway_code_is_stopped(runner: Any) -> None:
    with pytest.raises(KernelError):
        await code_kernel.execute(runner, "def f():\n    while True: pass\n", "f", [[]])


@pytest.mark.parametrize("surface", [0, 1, 2])
async def test_FR_KER_1_code_item_contract(runner: Any, surface: int) -> None:
    item = await code_kernel.generate(runner, SPEC, seed=3, surface=surface)
    KernelItem.model_validate(item)
    expected = await code_kernel.solve(runner, item)
    good = await code_kernel.check(runner, item, repr(expected))
    bad = await code_kernel.check(runner, item, repr(expected + 100))
    assert good["correct"] and not bad["correct"] and not good["judged"]
    if surface == 1:
        assert item["params"]["trace"]


async def test_FR_KER_1_exceptions_are_answers(runner: Any) -> None:
    code = "def head(xs):\n    return xs[0]\n"
    item = {"code": code, "params": {"function": "head", "args": [[]]}}
    assert (await code_kernel.check(runner, item, "raises IndexError"))["correct"]
    assert not (await code_kernel.check(runner, item, "0"))["correct"]
    assert not (await code_kernel.check(runner, item, "KeyError"))["correct"]
    with pytest.raises(AnswerError):  # D-103: asked again, whether or not the code raises
        await code_kernel.check(runner, item, "abc")
    fine = {"code": code, "params": {"function": "head", "args": [[5]]}}
    for said in ("raises IndexError", "IndexError", "StopIteration", "error"):
        assert not (await code_kernel.check(runner, fine, said))["correct"]
    with pytest.raises(AnswerError):
        await code_kernel.check(runner, fine, "abc")


def test_param_names() -> None:
    assert code_kernel.param_names("f(xs: list[tuple[int, int]], k: int = 3) -> int") == ["xs", "k"]
    assert code_kernel.param_names("g()") == []


@pytest.mark.parametrize(
    ("body", "answer", "ok"),
    [
        ("return True", "1", False),
        ("return True", "True", True),
        ("return True", "true", True),
        ("return 1", "True", False),
        ("return [0, 1]", "[False, True]", False),
        ("return 2.0", "2", True),
    ],
)
async def test_D_102_true_is_not_one(runner: Any, body: str, answer: str, ok: bool) -> None:
    item = {"code": f"def f():\n    {body}\n", "params": {"function": "f", "args": []}}
    assert (await code_kernel.check(runner, item, answer))["correct"] is ok


async def test_D_102_endless_output_is_cut_and_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    flood = "import sys\nwhile True: sys.stdout.write('x' * 65536)"
    monkeypatch.setattr(code_kernel, "nsjail_argv", lambda *_: [sys.executable, "-c", flood])
    for _ in range(5):  # a pipe left full made the wait hang now and then
        res = await asyncio.wait_for(
            code_kernel.NsjailRunner().run("", code_kernel.DEFAULT_LIMITS), timeout=4
        )
        assert res.stderr == "output limit" and res.exit_code == 137 and res.stdout == ""


async def test_D_102_a_silent_program_is_stopped_at_the_time_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    argv = [sys.executable, "-c", "import time; time.sleep(60)"]
    monkeypatch.setattr(code_kernel, "nsjail_argv", lambda *_: argv)
    limits = Limits(wall_seconds=-2)  # the runner waits wall + 3 seconds
    res = await asyncio.wait_for(code_kernel.NsjailRunner().run("", limits), timeout=5)
    assert res.stderr == "timeout" and res.exit_code == 137


async def test_D_102_noisy_errors_do_not_lose_the_result(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    noisy = "import sys\nsys.stderr.write('e' * 900000)\nprint('done')"
    monkeypatch.setattr(code_kernel, "nsjail_argv", lambda *_: [sys.executable, "-c", noisy])
    res = await code_kernel.NsjailRunner().run("", code_kernel.DEFAULT_LIMITS)
    assert res.stdout == "done\n" and res.exit_code == 0 and len(res.stderr) == 4000


FACT = "def fact(n):\n    if n < 2:\n        return 1\n    r = fact(n - 1)\n    return n * r\n"


async def test_D_102_a_trace_never_runs_through_the_question(runner: Any) -> None:
    spec = {**SPEC, "function_name": "fact", "reference_impl": FACT,
            "cases": [[1], [2], [3], [4], [5]]}  # fmt: skip
    traced = 0
    for seed in range(40):
        first = await code_kernel.generate(runner, spec, seed, 0)
        item = await code_kernel.generate(runner, spec, seed + 100, 1, [first["params"]["args"]])
        p = item["params"]
        assert p["args"] != first["params"]["args"]
        if p["trace"]:
            traced += 1
            assert p["trace_args"][0] < p["args"][0]  # a larger one would call the asked one
        else:
            assert item["surface"] == 0 and "Read the code" in item["prompt"]
    assert 0 < traced < 40


async def test_D_102_few_or_equal_inputs(runner: Any) -> None:
    one = {**SPEC, "cases": [CASES[0]] * 5}
    item = await code_kernel.generate(runner, one, 1, 1, [CASES[0]])
    assert item["surface"] == 0 and item["params"]["trace"] is None
    two = {**SPEC, "cases": [CASES[0], CASES[1], CASES[0]]}
    item = await code_kernel.generate(runner, two, 1, 0, [CASES[0], CASES[1], CASES[0]])
    assert item["params"]["args"] == CASES[1]  # all used: the one asked least


async def test_D_102_versions_that_return_true_and_one_disagree(runner: Any) -> None:
    a, b = "def f(x):\n    return True\n", "def f(x):\n    return 1\n"
    res = await code_kernel.differential(runner, a, b, "f", "f(x)", [[i] for i in range(5)], [])
    assert not res["agree"]


def test_D_102_same_looks_inside_dictionaries() -> None:
    from syncbud_kernels.answers import same

    assert same({"a": [1]}, {"a": [1]}) and not same({"a": 1}, {"a": True})
    assert not same({"a": 1}, {"b": 1})


async def test_D_102_a_trace_with_default_arguments_hides_the_answer_too(runner: Any) -> None:
    code = "def fact(n, memo=None):\n    if n < 2:\n        return 1\n    return n * fact(n - 1)\n"
    spec = {**SPEC, "function_name": "fact", "reference_impl": code,
            "cases": [[1], [2], [3], [4], [5]]}  # fmt: skip
    for seed in range(30):
        item = await code_kernel.generate(runner, spec, seed, 1, [[5]])
        assert item["params"]["trace"] is None  # fact(5) runs through every other input


async def test_D_102_after_all_inputs_the_oldest_comes_back(runner: Any) -> None:
    for seed in range(20):
        item = await code_kernel.generate(runner, SPEC, seed, 0, list(CASES))
        assert item["params"]["args"] == CASES[0]
    doubled = {**SPEC, "cases": [CASES[0]] * 4 + [CASES[1]]}
    got = [
        (await code_kernel.generate(runner, doubled, s, 0))["params"]["args"] for s in range(200)
    ]
    assert 60 < got.count(CASES[1]) < 140  # a repeated input counts once
