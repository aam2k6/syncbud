"""`code` kernel (FR-KER-1, FR-KER-2, FR-KER-6).

All code that runs here is untrusted (LLM-generated reference implementations, property
checks). It only ever runs through a `Runner`; in production that is nsjail with the SRS
limits. A small harness, prepended to the code, calls the function, records an optional
trace with `sys.settrace`, and prints one JSON line after a marker. The learner's answer is
compared with that result; the LLM never decides correctness.
"""

from __future__ import annotations

import asyncio
import json
import random
from dataclasses import dataclass
from typing import Any, Protocol

from .answers import AnswerError, normalise, parse_literal, show
from .sandbox import Limits, nsjail_argv

MARKER = "__SYNCBUD_RESULT__"
DEFAULT_LIMITS = Limits()
MAX_STEPS = 200
MAX_OUTPUT = 256_000


@dataclass(frozen=True, slots=True)
class RunResult:
    stdout: str
    stderr: str
    exit_code: int


class Runner(Protocol):
    async def run(self, script: str, limits: Limits) -> RunResult: ...


class NsjailRunner:
    """Runs a script in nsjail. At most `concurrency` jails at once."""

    def __init__(self, concurrency: int = 2) -> None:
        self._sem = asyncio.Semaphore(concurrency)

    async def run(self, script: str, limits: Limits) -> RunResult:
        async with self._sem:
            proc = await asyncio.create_subprocess_exec(
                *nsjail_argv(script, limits),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                out, err = await asyncio.wait_for(
                    proc.communicate(), timeout=limits.wall_seconds + 3
                )
            except TimeoutError:
                proc.kill()
                await proc.wait()
                return RunResult("", "timeout", 137)
            return RunResult(
                out[:MAX_OUTPUT].decode("utf-8", "replace"),
                err[:4000].decode("utf-8", "replace"),
                proc.returncode if proc.returncode is not None else 1,
            )


# The harness runs inside the jail with `python3 -I -S`. It only uses the standard library.
_HARNESS = r"""
import json, sys
def _j(v, d=0):
    if d > 20: return repr(v)
    if v is None or isinstance(v, (bool, int, str)): return v
    if isinstance(v, float): return int(v) if v.is_integer() else round(v, 9)
    if isinstance(v, (list, tuple)): return [_j(x, d + 1) for x in v]
    if isinstance(v, (set, frozenset)): return sorted((_j(x, d + 1) for x in v), key=repr)
    if isinstance(v, dict): return {str(k): _j(x, d + 1) for k, x in v.items()}
    return repr(v)
def _r(v):
    s = repr(v)
    return s if len(s) <= 120 else s[:117] + "..."
_steps = []
def _tracer(frame, event, arg):
    if frame.f_code.co_filename != "<syncbud>": return None
    if len(_steps) >= __MAX_STEPS__:
        sys.settrace(None); return None
    if event in ("call", "line", "return"):
        vs = [{"name": k, "value": _r(v)} for k, v in list(frame.f_locals.items())[:12] if not k.startswith("__")]
        _steps.append({"step": len(_steps), "line": frame.f_lineno, "event": event, "vars": vs})
    return _tracer
_req = json.loads(__REQUEST__)
_ns = {"__name__": "syncbud_user"}
_out = {"ok": True, "results": [], "trace": None}
try:
    exec(compile(_req["code"], "<syncbud>", "exec"), _ns)
    _fn = _ns[_req["function"]]
    for _i, _args in enumerate(_req["cases"]):
        _rec = {}
        try:
            if _req["trace"] and _i == 0: sys.settrace(_tracer)
            _res = _fn(*_args)
            sys.settrace(None)
            _rec["value"] = _j(_res)
            _checks = []
            for _expr in _req["checks"]:
                _env = dict(zip(_req["params"], _args)); _env["result"] = _res
                try: _checks.append(bool(eval(_expr, {"__builtins__": {"len": len, "sorted": sorted, "all": all, "any": any, "range": range, "sum": sum, "min": min, "max": max, "abs": abs, "set": set, "list": list, "isinstance": isinstance, "int": int}}, _env)))
                except Exception: _checks.append(False)
            _rec["checks"] = _checks
        except Exception as _e:
            sys.settrace(None)
            _rec["error"] = type(_e).__name__ + ": " + str(_e)[:200]
        _out["results"].append(_rec)
    if _req["trace"]: _out["trace"] = _steps
except Exception as _e:
    _out = {"ok": False, "error": type(_e).__name__ + ": " + str(_e)[:200]}
sys.stdout.write("\n__MARKER__" + json.dumps(_out) + "\n")
"""


class KernelError(RuntimeError):
    """The code could not be run (syntax error, crash, timeout). Safe to log."""


def harness(
    code: str,
    function: str,
    cases: list[list[Any]],
    params: list[str],
    checks: list[str],
    trace: bool,
) -> str:
    request = json.dumps(
        {
            "code": code,
            "function": function,
            "cases": cases,
            "params": params,
            "checks": checks,
            "trace": trace,
        }
    )
    return (
        _HARNESS.replace("__MAX_STEPS__", str(MAX_STEPS))
        .replace("__REQUEST__", repr(request))
        .replace("__MARKER__", MARKER)
    )


def param_names(signature: str) -> list[str]:
    """`f(xs: list[int], target: int) -> int` -> ["xs", "target"]. Never evaluated."""
    inside = signature.split("(", 1)[1].rsplit(")", 1)[0] if "(" in signature else ""
    names, depth, current = [], 0, ""
    for ch in inside + ",":
        if ch in "[(":
            depth += 1
        if ch in "])":
            depth -= 1
        if ch == "," and depth == 0:
            name = current.split(":")[0].split("=")[0].strip().lstrip("*")
            if name:
                names.append(name)
            current = ""
        else:
            current += ch
    return names


async def execute(
    runner: Runner,
    code: str,
    function: str,
    cases: list[list[Any]],
    *,
    params: list[str] | None = None,
    checks: list[str] | None = None,
    trace: bool = False,
    limits: Limits | None = None,
) -> dict[str, Any]:
    script = harness(code, function, cases, params or [], checks or [], trace)
    result = await runner.run(script, limits or DEFAULT_LIMITS)
    line = next((ln for ln in reversed(result.stdout.splitlines()) if ln.startswith(MARKER)), None)
    if line is None:
        reason = (
            "time or memory limit"
            if result.exit_code in (137, 139) or "timeout" in result.stderr
            else "crash"
        )
        raise KernelError(f"code did not finish ({reason}, exit {result.exit_code})")
    out: dict[str, Any] = json.loads(line[len(MARKER) :])
    if not out.get("ok"):
        raise KernelError(str(out.get("error", "error")))
    return out


async def differential(
    runner: Runner,
    code_a: str,
    code_b: str,
    function: str,
    signature: str,
    cases: list[list[Any]],
    checks: list[str],
) -> dict[str, Any]:
    """FR-KER-6: accept only if both implementations agree on >= 5 cases and every property
    check holds for implementation A."""
    if len(cases) < 5:
        return {"agree": False, "reason": "fewer than 5 cases"}
    params = param_names(signature)
    try:
        a = await execute(runner, code_a, function, cases, params=params, checks=checks)
        b = await execute(runner, code_b, function, cases, params=params)
    except KernelError as exc:
        return {"agree": False, "reason": str(exc)}
    for i, (ra, rb) in enumerate(zip(a["results"], b["results"], strict=True)):
        if "error" in ra or "error" in rb:
            return {"agree": False, "reason": f"case {i} raised an error"}
        if ra["value"] != rb["value"]:
            return {"agree": False, "reason": f"case {i} disagrees"}
        if not all(ra.get("checks", [])):
            return {"agree": False, "reason": f"case {i} fails a property check"}
    return {"agree": True, "reason": "ok", "results": [r["value"] for r in a["results"]]}


# ---- items (FR-LOOP-8 surfaces) ----------------------------------------------------------


async def generate(runner: Runner, spec: dict[str, Any], seed: int, surface: int) -> dict[str, Any]:
    """Output-prediction item. Surface 0: read the code. Surface 1: watch a traced run on one
    input, then predict another. Surface 2: predict for an input built from two cases."""
    rng = random.Random(f"code:{spec['function_name']}:{seed}")
    cases: list[list[Any]] = list(spec["cases"])
    rng.shuffle(cases)
    s = surface % 3
    target = cases[0]
    shown_case = cases[1] if len(cases) > 1 else cases[0]
    trace = None
    if s == 1:
        traced = await execute(
            runner, spec["reference_impl"], spec["function_name"], [shown_case], trace=True
        )
        trace = traced["trace"]
    if s == 2 and len(cases) > 2:
        target = cases[2]
    call = f"{spec['function_name']}({', '.join(json.dumps(a) for a in target)})"
    prompts = [
        f"Read the code. What does {call} return?",
        f"Step through the traced run, then predict: what does {call} return?",
        f"Predict the result of {call}. Answer as a Python value.",
    ]
    return {
        "kernel": "code",
        "family": spec["function_name"],
        "seed": seed,
        "surface": s,
        "prompt": prompts[s][:280],
        "tex": None,
        "code": spec["reference_impl"],
        "answer_kind": "json",
        "choices": None,
        "params": {
            "function": spec["function_name"],
            "args": target,
            "trace": trace,
            "trace_args": shown_case if trace else None,
        },
    }


async def solve(runner: Runner, item: dict[str, Any]) -> Any:
    out = await execute(runner, item["code"], item["params"]["function"], [item["params"]["args"]])
    rec = out["results"][0]
    if "error" in rec:
        return {"raises": rec["error"].split(":")[0]}
    return rec["value"]


async def check(runner: Runner, item: dict[str, Any], answer: str) -> dict[str, Any]:
    expected = await solve(runner, item)
    if isinstance(expected, dict) and "raises" in expected:
        correct = answer.strip().lower().startswith(("error", "raise", expected["raises"].lower()))
        exp_text = f"raises {expected['raises']}"
    else:
        try:
            correct = parse_literal(answer) == normalise(expected)
        except AnswerError as exc:
            return {
                "correct": False,
                "score": 0.0,
                "explanation": str(exc),
                "expected": show(expected)[:280],
                "judged": False,
            }
        exp_text = show(expected)[:280]
    return {
        "correct": correct,
        "score": 1.0 if correct else 0.0,
        "explanation": "Correct." if correct else "Not quite. Trace the code by hand once more.",
        "expected": exp_text,
        "judged": False,
    }
