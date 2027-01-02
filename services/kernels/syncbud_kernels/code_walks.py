"""Worked examples from a real traced run, with two predictions (FR-LOOP-3, D-130).

Everything shown comes from the recorded run. A `line` event fires before its line runs, so the
value after a line is read from the next event of the same call, never from the line event itself.
"""

from __future__ import annotations

import ast
import json
import random
import re
from collections.abc import Sequence
from typing import Any

from .answers import normalise, parse_literal, same
from .code_kernel import MAX_STEPS, KernelError, Runner, _calls, execute

VERSION = 1
RUNS = 6  # sandbox runs per pool
LONG = 40  # steps
KEEP = 4  # inputs the learner has not seen stay for the questions
Event = dict[str, Any]
ORDINALS = {1: "first", 2: "second", 3: "third"}


def _value(text: str) -> tuple[bool, Any]:
    """A recorded value, when it is complete and a learner could type it."""
    if text.endswith("...") or len(text) > 60:
        return False, None
    try:
        return True, normalise(ast.literal_eval(text))
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return False, None


def _after(trace: list[Event], i: int) -> int | None:
    """Index of the next event of the same call; deeper calls in between are skipped."""
    for j in range(i + 1, len(trace)):
        if trace[j]["depth"] == trace[i]["depth"]:
            return j
        if trace[j]["depth"] < trace[i]["depth"]:
            return None
    return None


def _pass(trace: list[Event], i: int) -> int:
    """How often this line has run in this call, this time included."""
    n = 0
    for e in reversed(trace[: i + 1]):
        if e["depth"] == trace[i]["depth"]:
            n += e["event"] == "line" and e["line"] == trace[i]["line"]
            if e["event"] == "call":
                break
    return n


def _only_a_literal(line: str) -> bool:
    """`total = 0`: the answer is written on the line."""
    if not (m := re.match(r"\s*\w+\s*=(?!=)(.*)", line)):
        return False
    try:
        ast.literal_eval(m[1].strip())
    except (ValueError, SyntaxError):
        return False
    return True


def _changes(trace: list[Event], lines: list[str]) -> list[dict[str, Any]]:
    """Every place where a variable of a real function gets a new, readable value."""
    out = []
    for i, e in enumerate(trace):
        j = _after(trace, i) if e["event"] == "line" else None
        line = lines[e["line"] - 1]
        if j is None or e["fn"].startswith("<") or _only_a_literal(line):
            continue
        before = {v["name"]: v["value"] for v in e["vars"]}
        after = {v["name"]: v["value"] for v in trace[j]["vars"]}
        new = [k for k, v in after.items() if before.get(k) != v]
        if len(after) == 12:  # the recorder leaves out the rest
            continue
        for name in new:
            ok, value = _value(after[name])
            was = before.get(name)
            if ok and name.isidentifier() and (was is None or _value(was)[0]):
                loop = re.match(r"\s*(async )?for\b", line) is not None
                out.append(
                    {
                        "at": i,
                        "name": name,
                        "was": was,
                        "now": after[name],
                        "value": value,
                        "loop": loop,
                    }
                )
    return out


def _times(n: int) -> str:
    return f", for the {ORDINALS.get(n, f'{n}th')} time in this call" if n > 1 else ""


def _step(at: int, say: str, question: str, value: Any, why: str) -> dict[str, Any]:
    return {
        "say": say,
        "ask": question,
        "answer_kind": "json",
        "value": json.dumps(value),
        "why": why,
        "upto": at,
    }


def steps(trace: list[Event], result: Any, call: str, code: str) -> list[dict[str, Any]] | None:
    """One prediction on the way and one about the result, or None without a good place."""
    lines = code.split("\n")
    if len(trace) >= MAX_STEPS or trace[-1]["event"] != "return" or trace[-1]["depth"] != 0:
        return None
    if len(json.dumps(result)) > 60:
        return None
    changes = _changes(trace, lines)

    def worth(c: dict[str, Any]) -> tuple[bool, bool, bool]:
        """An update that is worked out beats the next item of a loop; not the final answer."""
        return (not same(c["value"], result), not c["loop"], c["was"] is not None)

    if changes:
        top = max(map(worth, changes))
        good = [c for c in changes if worth(c) == top]
        c = good[len(good) // 2]
        e = trace[c["at"]]
        was = f"was {c['was']} and " if c["was"] is not None else ""
        first = _step(
            c["at"],
            f"The run has stopped just before line {e['line']}{_times(_pass(trace, c['at']))}.",
            f"What is the value of {c['name']} right after this line has run?",
            c["value"],
            f"{c['name']} {was}is now {c['now']}.",
        )
    else:  # recursion without variables: what an inner call gives back
        inner = [
            (i, e)
            for i, e in enumerate(trace)
            if e["event"] == "return"
            and e["depth"] > 0
            and not e["fn"].startswith("<")
            and _value(e["gives"])[0]
        ]
        if not inner:
            return None
        i, e = inner[len(inner) // 2]
        first = _step(
            i,
            f"The run is inside an inner call, at line {e['line']}, about to give back its result.",
            "What does this inner call give back?",
            _value(e["gives"])[1],
            f"It gives back {e['gives']} to the call that is waiting for it.",
        )
    if len(first["why"]) > 280:
        return None
    return [
        first,
        _step(
            len(trace) - 1,
            f"Now the run is at line {trace[-1]['line']}, at the end of {call}."[:280],
            "What does the whole call return?",
            result,
            f"It returns {trace[-1]['gives']}.",
        ),
    ]


def _nearby(cases: list[list[Any]]) -> list[list[Any]]:
    """More inputs of the same kind: a whole number between two that were given, or a shorter
    text or list. The program is run on them, so what is shown stays true."""
    out: list[list[Any]] = []
    for k in range(max(map(len, cases), default=0)):
        column = [c[k] for c in cases if len(c) > k]
        whole = [v for v in column if type(v) is int]
        for c in cases:
            if len(c) <= k:
                continue
            v = c[k]
            new: list[Any] = []
            if type(v) is int:
                new = [n for n in range(min(whole) + 1, max(whole)) if abs(n - v) <= 2]
            elif isinstance(v, (str, list)) and len(v) > 2:
                new = [v[:-1]]
            out += [[*c[:k], n, *c[k + 1 :]] for n in new]
    given = {json.dumps(c) for c in cases}
    return [c for key, c in {json.dumps(c): c for c in out}.items() if key not in given]


async def walk(
    runner: Runner, spec: dict[str, Any], seed: int, asked: Sequence[list[Any]] = ()
) -> dict[str, Any]:
    """An example on an input the learner has not had. Raises KernelError when none is left that
    keeps enough unseen inputs for the questions."""
    cases: list[list[Any]] = list({json.dumps(c): c for c in spec["cases"]}.values())
    had = {json.dumps(a) for a in asked}
    fresh = [c for c in cases if json.dumps(c) not in had]
    rng = random.Random(f"walk:{spec['function_name']}:{seed}")
    near = [c for c in _nearby(cases) if json.dumps(c) not in had]
    rng.shuffle(fresh)
    rng.shuffle(near)
    made: list[tuple[int, dict[str, Any]]] = []
    for pool in (fresh, near):
        for case in pool[:RUNS]:
            call = f"{spec['function_name']}({', '.join(json.dumps(a) for a in case)})"
            out = await execute(
                runner, spec["reference_impl"], spec["function_name"], [case], trace=True
            )
            rec, trace = out["results"][0], out["trace"]
            shows = [c for c in fresh if c == case or _calls(trace, c)]
            if "error" in rec or len(call) > 120 or len(fresh) - len(shows) < KEEP:
                continue
            found = steps(trace, rec["value"], call, spec["reference_impl"])
            if found is None:
                continue
            item = {
                "kernel": "code",
                "family": spec["function_name"],
                "prompt": f"Follow {call} step by step.",
                "tex": None,
                "code": spec["reference_impl"],
                "params": {"args": case, "trace": trace, "shows": shows},
            }
            made.append((len(trace), {"version": VERSION, "item": item, "steps": found}))
        if made:
            break
    if not made:
        raise KernelError("no example")
    # the richest run that is still comfortable to step through
    return max(made, key=lambda m: (m[0] <= LONG, m[0] if m[0] <= LONG else -m[0]))[1]


def check(step: dict[str, Any], answer: str) -> bool:
    return same(parse_literal(answer), json.loads(step["value"]))
