"""Test-only runner. It runs TRUSTED test code in a plain subprocess, so code-kernel logic can
be tested on hosts without nsjail. Production always uses NsjailRunner; the real jail is
tested by `make kernels-smoke` inside the container (CI e2e job)."""

from __future__ import annotations

import asyncio
import resource
import sys
from typing import Any

import pytest
from syncbud_kernels.code_kernel import RunResult
from syncbud_kernels.sandbox import Limits


def _limit() -> None:  # pragma: no cover - runs in the child
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024,) * 2)
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))


class TrustedSubprocessRunner:
    async def run(self, script: str, limits: Limits) -> RunResult:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-S",
            "-c",
            script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            preexec_fn=_limit,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=limits.wall_seconds + 1)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            return RunResult("", "timeout", 137)
        return RunResult(out.decode(), err.decode(), proc.returncode or 0)


@pytest.fixture
def runner() -> TrustedSubprocessRunner:
    return TrustedSubprocessRunner()


@pytest.fixture
def bsearch_spec() -> dict[str, Any]:
    code = (
        "def binary_search(xs, target):\n    lo, hi = 0, len(xs) - 1\n    while lo <= hi:\n"
        "        mid = (lo + hi) // 2\n        if xs[mid] == target:\n            return mid\n"
        "        if xs[mid] < target:\n            lo = mid + 1\n        else:\n            hi = mid - 1\n"
        "    return -1\n"
    )
    return {
        "function_name": "binary_search",
        "signature": "binary_search(xs: list[int], target: int) -> int",
        "description": "Index of target or -1",
        "reference_impl": code,
        "cases": [[[1, 3, 5], 3], [[1, 3, 5], 4], [[], 1], [[2], 2], [[1, 2, 3, 4, 5, 6], 6]],
        "property_checks": [],
    }
