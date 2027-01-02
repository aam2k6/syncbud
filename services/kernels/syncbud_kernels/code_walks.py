"""Worked examples from a real traced run, with two predictions (FR-LOOP-3, D-130).

Everything shown comes from the recorded run. A `line` event fires before its line runs, so the
value after a line is read from the next event of the same call, never from the line event itself.
Questions are only asked about plain one-line statements: a comprehension, a generator, a
statement over several lines or an exception makes "after this line" mean something else.
"""

from __future__ import annotations

import ast
import json
import random
from collections.abc import Sequence
from typing import Any

from .answers import normalise, parse_literal, same
from .code_kernel import MAX_STEPS, KernelError, Runner, _calls, execute

VERSION = 1
RUNS = 4  # sandbox runs per pool
SHORT, LONG = 10, 40  # steps of a run that is worth stepping through and still comfortable
KEEP = 4  # inputs the learner has not seen stay for the questions
Event = dict[str, Any]
ORDINALS = {1: "first", 2: "second", 3: "third"}
HIDDEN = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.Lambda, ast.NamedExpr)


def _typable(value: Any) -> bool:
    """A learner can type it exactly and learns something: no long text, decimals or None."""
    if value is None or isinstance(value, float):
        return False
    if isinstance(value, list):
        return all(map(_typable, value))
    if isinstance(value, dict):
        return all(map(_typable, value.values()))
    return True


def _value(text: str) -> tuple[bool, Any]:
    """A recorded value, when it is complete and a learner could type it."""
    if text.endswith("...") or len(text) > 60:
        return False, None
    try:
        value = normalise(ast.literal_eval(text))
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        return False, None
    return _typable(value), value


def _plain_lines(code: str) -> dict[int, ast.stmt] | None:
    """Line number -> the one plain statement on it. None when the program uses generators."""
    tree = ast.parse(code)
    nodes = list(ast.walk(tree))
    if any(isinstance(n, (ast.Yield, ast.YieldFrom, ast.Await)) for n in nodes):
        return None
    on_line: dict[int, list[ast.stmt]] = {}
    for n in nodes:
        if isinstance(n, ast.stmt):
            on_line.setdefault(n.lineno, []).append(n)
    out: dict[int, ast.stmt] = {}
    for line, found in on_line.items():
        s = found[0]
        if isinstance(s, ast.For):  # its first line only: the name and what it runs over
            one_line = s.iter.end_lineno == line and s.body[0].lineno > line
            parts = [*ast.walk(s.iter), *ast.walk(s.target)]
        else:
            one_line = s.end_lineno == line
            parts = list(ast.walk(s))
        plain = isinstance(s, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Expr, ast.For))
        if len(found) == 1 and plain and one_line and not any(isinstance(p, HIDDEN) for p in parts):
            out[line] = s
    return out


def _written_out(s: ast.stmt) -> bool:
    """`total = 0`: the answer is on the line."""
    if not isinstance(s, (ast.Assign, ast.AnnAssign)) or s.value is None:
        return False
    try:
        ast.literal_eval(s.value)
    except (ValueError, TypeError):
        return False
    return True


def _after(trace: list[Event], i: int) -> int | None:
    """Index of the next event of the same call; deeper calls in between are skipped."""
    for j in range(i + 1, len(trace)):
        if trace[j]["depth"] == trace[i]["depth"]:
            return j
        if trace[j]["depth"] < trace[i]["depth"]:
            return None
    return None


def _call_of(trace: list[Event], i: int) -> int:
    """Index of the event that started the call which event `i` belongs to."""
    return next(
        k
        for k in range(i, -1, -1)
        if trace[k]["depth"] == trace[i]["depth"] and trace[k]["event"] == "call"
    )


def _where(trace: list[Event], i: int) -> str:
    """Names the inner call: several of them are on the way at once in a recursion."""
    if trace[i]["depth"] == 0:
        return ""
    c = trace[_call_of(trace, i)]
    args = ", ".join(f"{v['name']} = {v['value']}" for v in c["vars"])
    return f" in the inner call {c['fn']}({args})"


def _changes(trace: list[Event], code: str) -> list[dict[str, Any]]:
    """Every place where a plain line gives a variable a new, readable value."""
    plain = _plain_lines(code)
    out = []
    for i, e in enumerate(trace if plain else []):
        s = (plain or {}).get(e["line"])
        j = _after(trace, i) if e["event"] == "line" and s is not None else None
        if j is None or s is None or _written_out(s):
            continue
        before = {v["name"]: v["value"] for v in e["vars"]}
        after = {v["name"]: v["value"] for v in trace[j]["vars"]}
        if len(after) == 12:  # the recorder leaves out the rest
            continue
        start = _call_of(trace, i)
        nth = sum(
            x["event"] == "line" and x["line"] == e["line"] and x["depth"] == e["depth"]
            for x in trace[start : i + 1]
        )
        for name in (k for k, v in after.items() if before.get(k) != v):
            ok, value = _value(after[name])
            was = before.get(name)
            if ok and name.isidentifier() and (was is None or len(was) <= 60):
                out.append(
                    {
                        "at": i,
                        "next": j,
                        "nth": nth,
                        "name": name,
                        "was": was,
                        "now": after[name],
                        "value": value,
                        "loop": isinstance(s, ast.For),
                    }
                )
    return out


def _step(at: int, say: str, question: str, value: Any, text: str, why: str) -> dict[str, Any]:
    return {
        "say": say,
        "ask": question,
        "answer_kind": "json",
        "value": json.dumps(value),
        "text": text,  # as the program writes it: {7: 2}, True
        "why": why,
        "upto": at,
    }


def _returned_name(code: str, line: int) -> str | None:
    for n in ast.walk(ast.parse(code)):
        if isinstance(n, ast.Return) and n.lineno == line and isinstance(n.value, ast.Name):
            return n.value.id
    return None


def steps(trace: list[Event], result: Any, call: str, code: str) -> list[dict[str, Any]] | None:
    """One prediction on the way, then the result of the whole run from there. None without a
    good place to ask."""
    if not trace or len(trace) >= MAX_STEPS or _plain_lines(code) is None:
        return None
    seen = [v["value"] for e in trace for v in e["vars"]] + [e.get("gives", "") for e in trace]
    if any(" at 0x" in t for t in seen):  # objects without a readable form, only an address
        return None
    end = trace[-1]
    if end["event"] != "return" or end["depth"] != 0:
        return None
    ok, gives = _value(end["gives"])
    if not ok or not same(gives, normalise(result)):  # a type that has no plain way to write it
        return None
    final = _returned_name(code, end["line"])

    def known(at: int) -> bool:
        """The returned variable already holds the result when the run stands at `at`."""
        names = {v["name"]: v["value"] for v in trace[at]["vars"] if trace[at]["depth"] == 0}
        return final is not None and names.get(final) == end["gives"]

    good = [
        c for c in _changes(trace, code) if not same(c["value"], gives) and not known(c["next"])
    ]
    if good:

        def worth(c: dict[str, Any]) -> tuple[bool, bool]:
            """An update that is worked out beats the next item of a loop."""
            return (not c["loop"], c["was"] is not None)

        top = max(map(worth, good))
        good = [c for c in good if worth(c) == top]
        c = good[len(good) // 2]
        nth = c["nth"]
        times = f", for the {ORDINALS.get(nth, f'{nth}th')} time" if nth > 1 else ""
        was = f"was {c['was']} and " if c["was"] is not None else ""
        upto = c["next"]
        first = _step(
            c["at"],
            f"The run has stopped just before line {trace[c['at']]['line']}{times}"
            f"{_where(trace, c['at'])}.",
            f"What is the value of {c['name']} right after this line has run?",
            c["value"],
            c["now"],
            f"{c['name']} {was}is now {c['now']}.",
        )
    else:  # recursion without variables: what an inner call gives back
        inner = [
            i
            for i, e in enumerate(trace)
            if e["event"] == "return"
            and e["depth"] > 0
            and not e["fn"].startswith("<")
            and _value(e["gives"])[0]
            and not same(_value(e["gives"])[1], gives)
            and _returned_name(code, e["line"]) is None
        ]
        if not inner:
            return None
        i = inner[len(inner) // 2]
        e, upto = trace[i], i + 1
        first = _step(
            i,
            f"The run has stopped at line {e['line']}{_where(trace, i)}. That call is about to give "
            "back its result.",
            "What does this inner call give back?",
            _value(e["gives"])[1],
            e["gives"],
            f"It gives back {e['gives']} to the call that is waiting for it.",
        )
    last = _step(
        min(upto, len(trace) - 1),
        "Now let the rest of the program run in your head, or on paper.",
        f"What does {call} return in the end?",
        gives,
        end["gives"],
        f"It returns {end['gives']}. Step through the rest of the run to see how.",
    )
    texts = [s[k] for s in (first, last) for k in ("say", "ask", "why")]
    return [first, last] if all(len(t) <= 280 for t in texts) else None


def _nearby(cases: list[list[Any]]) -> list[list[Any]]:
    """More inputs of the same kind: a whole number between two that were given, or a shorter
    text or list when it is the only one (two lists may have to be equally long)."""
    out: list[list[Any]] = []
    for c in cases:
        several = sum(isinstance(v, (str, list, dict)) for v in c) > 1
        for k, v in enumerate(c):
            new: list[Any] = []
            if type(v) is int:
                whole = [d[k] for d in cases if len(d) > k and type(d[k]) is int]
                new = [n for n in range(min(whole) + 1, max(whole)) if abs(n - v) <= 2]
            elif isinstance(v, (str, list)) and len(v) > 2 and not several:
                new = [v[:-1]]
            out += [[*c[:k], n, *c[k + 1 :]] for n in new]
    given = {json.dumps(c) for c in cases}
    return [c for key, c in {json.dumps(c): c for c in out}.items() if key not in given]


async def walk(
    runner: Runner,
    spec: dict[str, Any],
    seed: int,
    asked: Sequence[list[Any]] = (),
    questions: Sequence[list[Any]] = (),
) -> dict[str, Any]:
    """An example on an input the learner has not had. Raises KernelError when none is left that
    keeps enough unseen inputs for the questions. A run that itself makes the call of one of the
    `questions` is not used: it would show the answer."""
    cases: list[list[Any]] = list({json.dumps(c): c for c in spec["cases"]}.values())
    had = {json.dumps(a) for a in asked}
    fresh = [c for c in cases if json.dumps(c) not in had]
    rng = random.Random(f"walk:{spec['function_name']}:{seed}")
    near = [c for c in _nearby(cases) if json.dumps(c) not in had]
    rng.shuffle(fresh)
    rng.shuffle(near)
    made: list[tuple[int, dict[str, Any]]] = []
    for pool, needed in ((fresh, KEEP + 1), (near, KEEP)):
        for case in pool[:RUNS] if len(fresh) >= needed and not made else []:
            call = f"{spec['function_name']}({', '.join(map(repr, case))})"
            try:
                out = await execute(
                    runner, spec["reference_impl"], spec["function_name"], [case], trace=True
                )
            except KernelError:  # an input it never ends on: one slow try is enough
                break
            rec, trace = out["results"][0], out["trace"]
            shows = [c for c in fresh if c == case or _calls(trace, c)]
            if "error" in rec or out["raised"] or len(call) > 120:
                continue
            if len(fresh) - len(shows) < KEEP or any(_calls(trace, q) for q in questions):
                continue
            found = steps(trace, rec["value"], call, spec["reference_impl"])
            if found is None:
                continue
            item = {
                "kernel": "code",
                "family": spec["function_name"],
                "surface": 1,
                "prompt": f"Follow {call} step by step.",
                "tex": None,
                "code": spec["reference_impl"],
                "params": {"args": case, "trace": trace, "shows": shows},
            }
            made.append((len(trace), {"version": VERSION, "item": item, "steps": found}))
            if SHORT <= len(trace) <= LONG:
                break
    if not made:
        raise KernelError("no example")
    return max(made, key=lambda m: (m[0] <= LONG, m[0] if m[0] <= LONG else -m[0]))[1]


def check(step: dict[str, Any], answer: str) -> bool:
    return same(parse_literal(answer), json.loads(step["value"]))
