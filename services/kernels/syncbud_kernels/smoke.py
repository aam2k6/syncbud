"""`make kernels-smoke`: prove the sandbox limits hold inside the kernels container.

Exits non-zero if any check fails. Each check runs a tiny program in nsjail.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from collections.abc import Awaitable

from syncbud_kernels import code_kernel
from syncbud_kernels.code_kernel import NsjailRunner
from syncbud_kernels.sandbox import nsjail_argv

CHECKS: list[tuple[str, str, bool]] = [
    # (name, program, should_succeed)
    ("runs code", "print(sum(range(10)))", True),
    ("no network", "import socket; socket.create_connection(('1.1.1.1', 53), timeout=1)", False),
    ("read-only fs", "open('/tmp/x', 'w').write('x')", False),
    ("memory limit", "b = bytearray(400 * 1024 * 1024)", False),
    ("cpu/wall limit", "while True: pass", False),
    ("no child processes", "import os, sys; sys.exit(0 if os.fork() >= 0 else 1)", False),
    # Python itself sets LC_CTYPE (PEP 538); nothing from the container leaks in.
    (
        "empty environment",
        "import os, sys; sys.exit(1 if set(os.environ) - {'LC_CTYPE'} else 0)",
        True,
    ),
]


def main() -> int:
    failures = _jail_checks() + asyncio.run(_code_kernel_checks())
    return 1 if failures else 0


_BSEARCH = """def binary_search(xs, target):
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
_BSEARCH_B = """def binary_search(xs, target):
    for i, x in enumerate(xs):
        if x == target:
            return i
    return -1
"""
_CASES = [[[1, 3, 5], 3], [[1, 3, 5], 4], [[], 1], [[2], 2], [[1, 2, 3, 4, 5, 6], 6]]


async def _code_kernel_checks() -> int:
    """FR-KER-1/2/6 contract checks through the real jail."""
    runner = NsjailRunner()
    failures = 0

    async def check(name: str, coro: Awaitable[bool]) -> None:
        nonlocal failures
        try:
            ok = await coro
        except Exception as exc:
            ok = False
            name += f" ({type(exc).__name__}: {exc})"
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        failures += not ok

    async def run_values() -> bool:
        out = await code_kernel.execute(runner, _BSEARCH, "binary_search", _CASES)
        return [r["value"] for r in out["results"]] == [1, -1, -1, 0, 5]

    async def trace() -> bool:
        out = await code_kernel.execute(runner, _BSEARCH, "binary_search", [_CASES[0]], trace=True)
        return bool(out["trace"]) and out["trace"][0]["event"] == "call"

    async def agree() -> bool:
        res = await code_kernel.differential(
            runner,
            _BSEARCH,
            _BSEARCH_B,
            "binary_search",
            "binary_search(xs, target)",
            _CASES,
            ["result == -1 or xs[result] == target"],
        )
        return bool(res["agree"])

    async def disagree() -> bool:
        wrong = _BSEARCH_B.replace("return i", "return i + 1")
        res = await code_kernel.differential(
            runner, _BSEARCH, wrong, "binary_search", "binary_search(xs, target)", _CASES, []
        )
        return not res["agree"]

    async def infinite_loop_contained() -> bool:
        try:
            await code_kernel.execute(runner, "def f():\n    while True: pass\n", "f", [[]])
        except code_kernel.KernelError:
            return True
        return False

    await check("code kernel runs cases", run_values())
    await check("code kernel traces", trace())
    await check("differential accepts agreeing implementations", agree())
    await check("differential rejects a disagreement", disagree())
    await check("runaway code is stopped", infinite_loop_contained())
    return failures


def _jail_checks() -> int:
    failures = 0
    for name, program, should_succeed in CHECKS:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
            nsjail_argv(program), capture_output=True, text=True, timeout=10, check=False
        )
        ok = (proc.returncode == 0) == should_succeed
        if name == "runs code":
            ok = ok and proc.stdout.strip() == "45"
        print(f"{'PASS' if ok else 'FAIL'}  {name} (exit {proc.returncode})")
        failures += not ok
    return failures


if __name__ == "__main__":
    sys.exit(main())
