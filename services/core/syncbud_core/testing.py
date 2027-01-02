"""Test doubles shared by the core, worker and API tests. Never used by running services."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Sequence
from typing import Any

from .compiler.pipeline import Grounding, SourceRef
from .llm.transport import ChatReply, ChatRequest
from .retrieval.search import Passage

LABELS = [
    "Probability basics",
    "Conditional probability",
    "Prior belief",
    "Likelihood",
    "Posterior update",
    "Base rate fallacy",
]

SKELETON = {
    "concepts": [{"label": lab, "summary": f"About {lab.lower()}."} for lab in LABELS],
    "failure_modes": [{"label": "Ignoring the base rate", "concepts": [5, 4]}],
    "prereqs": [
        {"from": 0, "to": 1},
        {"from": 1, "to": 2},
        {"from": 1, "to": 3},
        {"from": 2, "to": 4},
        {"from": 3, "to": 4},
        {"from": 4, "to": 5},
    ],
}
GOOD_CODE = "def count_heads(flips):\n    return sum(1 for f in flips if f == 'H')\n"
OTHER_CODE = "def count_heads(flips):\n    n = 0\n    for f in flips:\n        if f == 'H':\n            n += 1\n    return n\n"
CASES = [[["H", "T"]], [[]], [["H"]], [["T", "T"]], [["H", "H", "T"]]]


def details_reply(req: ChatRequest) -> dict[str, Any]:
    text = req.messages[1]["content"]
    out = []
    for m in re.finditer(r"^(\d+): (.+?)(?: - |$)", text, re.MULTILINE):
        i, lab = int(m.group(1)), m.group(2)
        if i >= len(LABELS) and lab != "Base rate":
            continue
        oracle = {0: "code", 4: "math"}.get(i, "rubric")
        out.append(
            {
                "index": i,
                "relations": [
                    {
                        "subject": lab,
                        "relation": "relates to",
                        "object": "evidence",
                        "essential": True,
                    }
                ],
                "oracle": oracle,
                "math_family": "prob.bayes" if oracle == "math" else None,
                "rubric": ["Names the parts"] if oracle == "rubric" else [],
            }
        )
    return {"concepts": out}


class FakeLLM:
    def __init__(
        self, safety: str = "allow", mix: dict[str, float] | None = None, code_b: str = OTHER_CODE
    ) -> None:
        self.safety, self.code_b = safety, code_b
        self.mix = mix or {"knowledge": 0.8, "skill": 0.2, "project": 0.0, "habit": 0.0}
        self.calls: list[str] = []
        self.routed: list[tuple[str, str]] = []  # (schema, model) per call

    async def complete(self, req: ChatRequest) -> ChatReply:
        self.calls.append(req.schema_name)
        self.routed.append((req.schema_name, req.model))
        reply: dict[str, Any]
        match req.schema_name:
            case "SafetyVerdict":
                reply = {
                    "verdict": self.safety,
                    "category": "none" if self.safety == "allow" else "violent",
                }
            case "AimTypeMix":
                reply = self.mix
            case "GraphSkeleton":
                reply = SKELETON
            case "ConceptDetails":
                reply = details_reply(req)
            case "CodeDraft":
                code = GOOD_CODE if "Variant: A" in req.messages[0]["content"] else self.code_b
                reply = {
                    "function_name": "count_heads",
                    "signature": "count_heads(flips: list[str]) -> int",
                    "description": "Counts heads.",
                    "code": code,
                    "cases": CASES,
                    "property_checks": ["result >= 0"],
                }
            case "CoverageAdditions":
                reply = {
                    "additions": [
                        {
                            "topic": 0,
                            "label": "Base rate",
                            "summary": "How common the condition is before any evidence.",
                        }
                    ]
                }
            case "RubricItems":
                reply = {
                    "items": [
                        {
                            "prompt": f"Q{k}?",
                            "choices": ["apple", "brick", "cloud"],
                            "correct": k % 3,
                            "why": "Because.",
                        }
                        for k in range(3)
                    ]
                }
            case _:
                raise AssertionError(req.schema_name)
        return ChatReply(json.dumps(reply))


class TrustedRunner:
    """Runs TRUSTED test code in a plain subprocess (no jail). Tests only."""

    async def run(self, script: str, limits: Any) -> Any:
        import asyncio
        import sys

        from syncbud_kernels.code_kernel import RunResult

        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-S",
            "-c",
            script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=5)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            return RunResult("", "timeout", 137)
        return RunResult(out.decode(), err.decode(), proc.returncode or 0)


class FakeKernels:
    """The real kernel logic in-process (math) or via TrustedRunner (code). The compile-time
    differential is scripted so tests can force agreement or disagreement."""

    def __init__(self) -> None:
        self.ops: list[str] = []

    async def run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
        from syncbud_kernels.answers import AnswerError

        from .compiler.kernels import UnreadableAnswerError

        try:
            return await self._run(kernel, op, payload)
        except AnswerError as exc:  # as the runner's HTTP 400
            raise UnreadableAnswerError(str(exc)) from exc

    async def _run(self, kernel: str, op: str, payload: dict[str, Any]) -> dict[str, Any]:
        from syncbud_kernels import code_kernel, code_walks, math_kernel, walks

        from .compiler.kernels import KernelCallError

        self.ops.append(f"{kernel}.{op}")
        if op == "check_step":
            right = (walks if kernel == "math" else code_walks).check(
                payload["step"], payload["answer"]
            )
            return {"correct": right}
        if op == "walk" and kernel == "math":
            return walks.walk(payload["family"], payload["seed"], payload.get("asked", []))
        if op == "walk":
            try:
                return await code_walks.walk(
                    TrustedRunner(),
                    payload["spec"],
                    payload["seed"],
                    payload.get("asked", []),
                    payload.get("questions", []),
                )
            except code_kernel.KernelError as exc:  # as the runner's HTTP 422
                raise KernelCallError(str(exc)) from exc
        if kernel == "math":
            if op == "generate":
                return math_kernel.generate(
                    payload["family"], payload["seed"], payload["surface"]
                ).as_dict()
            if op == "check":
                return math_kernel.check(payload["item"], payload["answer"])
            return {"expected": str(math_kernel.solve(payload["item"]))}
        if op == "differential":
            agree = (
                payload["code_a"].replace(" ", "") == payload["code_b"].replace(" ", "")
                or "n += 1" in payload["code_b"]
            )
            return {"agree": agree, "reason": "ok" if agree else "case 0 disagrees"}
        runner = TrustedRunner()
        if op == "generate":
            return await code_kernel.generate(
                runner,
                payload["spec"],
                payload["seed"],
                payload["surface"],
                payload.get("asked", []),
            )
        if op == "check":
            return await code_kernel.check(runner, payload["item"], payload["answer"])
        return {"expected": await code_kernel.solve(runner, payload["item"])}


async def ground(aim: str, upload_ids: Sequence[str]) -> Grounding:
    p = Passage(
        "x",
        "doc1",
        "Bayes' theorem",
        "https://en.wikipedia.org/wiki/Bayes%27_theorem",
        "Intro",
        "Bayes theorem updates a prior belief with the likelihood of evidence to a posterior.",
        1.0,
    )
    return Grounding([p], [], {"doc1": SourceRef("wikipedia", "Bayes' theorem", p.source_url)})


async def start_questions(loop: Any, user_id: Any, concept: Any) -> dict[str, Any]:
    """Open a concept and go past its worked example, as with the "Let me try" button."""
    view: dict[str, Any] = await loop.start(user_id, concept)
    if view["stage"] == "TEACH":
        lesson = uuid.UUID(view["teach"]["lesson_id"])
        view = (await loop.act(user_id, lesson, "let_me_try", ""))["concept"]
    return view
