"""Worked examples with two predictions for the plain Teach stage (FR-LOOP-3, D-130).

`walk(family, seed)` is a normal item of the math kernel plus its steps. The words are fixed
templates and every number is computed here; no model writes any of it. A step with an `ask` is a
prediction: the learner answers first, then sees `value` and `why`. Dull numbers (a zero, a step
that is already the answer) are drawn again.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from fractions import Fraction
from typing import Any

import sympy as sp

from . import math_kernel
from .answers import AnswerError, parse_int, rational_matches, show
from .math_kernel import X, _f, _pct, _plain, _poly

VERSION = 1
TRIES = 200
Step = dict[str, Any]
Walk = Callable[[dict[str, Any]], list[Step] | None]
WALKS: dict[str, tuple[int, Walk]] = {}  # family -> (wording of the example, steps)


def _walk(family: str, surface: int = 0) -> Callable[[Walk], Walk]:
    def register(fn: Walk) -> Walk:
        WALKS[family] = (surface, fn)
        return fn

    return register


def tell(say: str) -> Step:
    return {"say": say, "ask": None, "answer_kind": None, "value": None, "why": None}


def ask(say: str, question: str, value: Fraction | int, why: str, kind: str = "") -> Step:
    v = Fraction(value)
    return {
        "say": say,
        "ask": question,
        "answer_kind": kind or ("integer" if v.denominator == 1 else "rational"),
        "value": show(v),
        "why": why,
    }


def _neg(n: Fraction | int) -> str:
    """A negative number inside a calculation gets brackets: 3 × (-2)."""
    return f"({show(Fraction(n))})" if n < 0 else show(Fraction(n))


def _terms(e: sp.Expr, x: int) -> str:
    """The value of each term of a polynomial at x, as a sum."""
    parts = sp.Poly(e, X).terms()
    return " + ".join(_neg(Fraction(str(c)) * Fraction(x) ** k[0]) for k, c in parts)


def _below(coeffs: list[int], a: int, b: int) -> bool:
    """A polynomial up to x² is negative somewhere between a and b."""
    points = [Fraction(a), Fraction(b)]
    if len(coeffs) == 3:
        vertex = Fraction(-coeffs[1], 2 * coeffs[2])
        points += [vertex] if a < vertex < b else []
    return min(sum(c * x**i for i, c in enumerate(coeffs)) for x in points) < 0


@_walk("prob.bayes", 1)
def _bayes(p: dict[str, Any]) -> list[Step]:
    prior, sens, fpr = _f(p["prior"]), _f(p["sensitivity"]), _f(p["false_positive"])
    spam, normal = sens * prior, fpr * (1 - prior)
    return [
        tell("Flagged emails come from two groups: spam, and normal emails flagged by mistake."),
        ask(
            f"First group. {_pct(prior)} of all emails are spam, and {_pct(sens)} of those are flagged.",
            "What share of all emails is spam and flagged?",
            spam,
            f"Take {_pct(sens)} of {_pct(prior)}: {sens} × {prior} = {spam}.",
            "rational",
        ),
        ask(
            f"Second group. {_pct(1 - prior)} are normal, and {_pct(fpr)} of those are flagged: "
            f"{fpr} × {1 - prior} = {normal} of all emails.",
            "What share of all emails is flagged, spam or not?",
            spam + normal,
            f"Add the two groups: {spam} + {normal} = {spam + normal}.",
            "rational",
        ),
        tell(
            "An email is flagged, so only the flagged ones matter now. The chance of spam is the spam "
            f"part of them: {spam} ÷ {spam + normal} = {spam / (spam + normal)}."
        ),
    ]


@_walk("prob.independent_events", 1)
def _independent(p: dict[str, Any]) -> list[Step] | None:
    if p["ask"] != "at_least_one":
        return None
    a, b = _f(p["a"]), _f(p["b"])
    if a == Fraction(1, 2):
        return None
    none = (1 - a) * (1 - b)
    return [
        tell(
            "Independent means that one result does not change the chances of the other. Then the "
            "chance that two things both happen is the product of their chances."
        ),
        ask(
            "“At least one” is easier from the other side: the only other case is no success at all.",
            f"The die succeeds with probability {a}. What is the probability that it does not?",
            1 - a,
            f"The two cases add up to 1: 1 - {a} = {1 - a}.",
            "rational",
        ),
        ask(
            f"The spinner does not succeed with probability 1 - {b} = {1 - b}.",
            "What is the probability that neither succeeds?",
            none,
            f"Both must fail, so multiply: {1 - a} × {1 - b} = {none}.",
            "rational",
        ),
        tell(f"At least one success is everything else: 1 - {none} = {1 - none}."),
    ]


@_walk("prob.combinations")
def _combinations(p: dict[str, Any]) -> list[Step]:
    n, k = p["n"], p["k"]
    ordered, orders = math.perm(n, k), math.factorial(k)
    return [
        ask(
            f"Start by picking the {k} people one after another, as if the order mattered. There are "
            f"{n} choices for the first person, then {n - 1} for the second, and so on.",
            f"How many ways are there to pick {k} people in order?",
            ordered,
            f"{' × '.join(str(n - i) for i in range(k))} = {ordered}.",
        ),
        ask(
            "A committee has no order, so the same people were counted several times.",
            f"In how many orders can the same {k} people be picked?",
            orders,
            f"{' × '.join(str(k - i) for i in range(k))} = {orders}.",
        ),
        tell(
            f"Every committee was counted {orders} times, so divide: {ordered} ÷ {orders} = "
            f"{ordered // orders}."
        ),
    ]


@_walk("prob.expected_value", 1)
def _expected(p: dict[str, Any]) -> list[Step] | None:
    vs, qs = p["values"], [_f(q) for q in p["probs"]]
    parts = [v * q for v, q in zip(vs, qs, strict=True)]
    if 0 in vs or sum(parts) in (0, parts[0]):
        return None
    return [
        tell("The expected value weighs each value by how often it comes up."),
        ask(
            "Multiply each value by its probability.",
            f"What does the value {vs[0]} with probability {qs[0]} contribute?",
            parts[0],
            f"{_neg(vs[0])} × {qs[0]} = {parts[0]}.",
            "rational",
        ),
        ask(
            f"The other two contribute {_neg(vs[1])} × {qs[1]} = {parts[1]} and "
            f"{_neg(vs[2])} × {qs[2]} = {parts[2]}.",
            "What is E[X]?",
            sum(parts),
            f"Add all three: {' + '.join(_neg(x) for x in parts)} = {sum(parts)}.",
            "rational",
        ),
    ]


@_walk("algebra.linear_equation")
def _linear(p: dict[str, Any]) -> list[Step] | None:
    a, b, c = p["a"], p["b"], p["c"]
    if b == 0 or c == b or c == 0:
        return None
    verb, back = ("added", "Subtract") if b > 0 else ("subtracted", "Add")
    x = Fraction(c - b, a)
    return [
        tell(
            "An equation stays true when you do the same thing to both sides. The aim is x alone."
        ),
        ask(
            f"{abs(b)} is {verb} on the left. {back} {abs(b)} on both sides, so that only {a}x is left there.",
            f"What is {a}x equal to?",
            c - b,
            f"{c} {'-' if b > 0 else '+'} {abs(b)} = {c - b}.",
        ),
        ask(
            f"Now {a}x = {c - b}: x is multiplied by {a}. Divide both sides by {a}.",
            "What is x?",
            x,
            f"{c - b} ÷ {_neg(a)} = {x}.",
            "rational",
        ),
        tell(f"Check it in the equation: {a} × {_neg(x)} {'+' if b > 0 else '-'} {abs(b)} = {c}."),
    ]


@_walk("algebra.quadratic_roots")
def _quadratic(p: dict[str, Any]) -> list[Step] | None:
    r1, r2 = sorted((p["r1"], p["r2"]))
    if 0 in (r1, r2) or r1 + r2 == 0:
        return None
    s, q = r1 + r2, r1 * r2

    def factor(r: int) -> str:
        return f"(x {'-' if r > 0 else '+'} {abs(r)})"

    return [
        tell(
            "If the roots are p and q, the equation is (x - p)(x - q) = 0. Multiplied out, that is "
            "x² - (p + q)x + pq = 0."
        ),
        ask(
            "Compare that with the equation here. The number without x is pq, so "
            f"pq = {q}. The number in front of x is minus the sum.",
            "What is p + q?",
            s,
            f"The number in front of x is {-s}, so p + q = {s}.",
        ),
        ask(
            f"Look for two numbers with product {q} and sum {s}.",
            "What is the larger of the two?",
            r2,
            f"{_neg(r1)} × {_neg(r2)} = {q} and {_neg(r1)} + {_neg(r2)} = {s}.",
        ),
        tell(
            f"So the equation is {factor(r1)}{factor(r2)} = 0. A product is 0 only when a factor is 0: "
            f"x = {r1} or x = {r2}. The larger root is {r2}."
        ),
    ]


@_walk("calculus.derivative_at_point")
def _derivative(p: dict[str, Any]) -> list[Step] | None:
    coeffs, x0 = p["coeffs"], p["x0"]
    n, c = len(coeffs) - 1, coeffs[-1]
    f = _poly(coeffs)
    d = sp.expand(sp.diff(f, X))
    if x0 in (0, 1) or not any(coeffs[1:-1]):
        return None
    value = Fraction(int(d.subs(X, x0)))
    low = "x" if n == 2 else _plain(X ** (n - 1))
    return [
        tell(
            "f'(x) is the slope of f at x. Each term is done alone: multiply its number by the power, "
            "then lower the power by 1. A number without x has slope 0."
        ),
        ask(
            f"Take the term {_plain(c * X**n)} first.",
            f"In its derivative, which number stands in front of {low}?",
            n * c,
            f"The number times the power: {_neg(c)} × {n} = {n * c}.",
        ),
        ask(
            f"All terms together: f'(x) = {_plain(d)}.",
            f"What is f'({x0})?",
            value,
            f"Put x = {x0} into each term: {_terms(d, x0)} = {value}.",
        ),
        tell(f"So at x = {x0} the graph of f has the slope {value}."),
    ]


@_walk("calculus.definite_integral")
def _integral(p: dict[str, Any]) -> list[Step] | None:
    a, b = p["a"], p["b"]
    big = sp.expand(sp.integrate(_poly(p["coeffs"]), X))
    at = {x: Fraction(str(big.subs(X, x))) for x in (a, b)}
    total = at[b] - at[a]
    if b == 0 or at[a] == 0 or total in (0, at[b]):
        return None
    return [
        tell(
            "Look for a function F whose derivative is the function in the integral. The integral from "
            "a to b is then F(b) - F(a)."
        ),
        ask(
            f"Here F(x) = {_plain(big)}.",
            f"What is F({b})?",
            at[b],
            f"Put x = {b} into each term: {_terms(big, b)} = {at[b]}.",
            "rational",
        ),
        ask(
            f"In the same way, F({a}) = {at[a]}.",
            f"What is the integral from {a} to {b}?",
            total,
            f"F({b}) - F({a}) = {at[b]} - {_neg(at[a])} = {total}.",
            "rational",
        ),
        tell(
            "Part of this graph lies below the x-axis. That part counts as negative."
            if _below(p["coeffs"], a, b)
            else "This graph is never below the x-axis here, so the integral is the area under it."
        ),
    ]


@_walk("stats.mean")
def _mean(p: dict[str, Any]) -> list[Step] | None:
    xs = p["xs"]
    total, n = sum(xs), len(xs)
    if total == 0:
        return None
    return [
        tell("The mean is the value each number would have if the total were shared out equally."),
        ask(
            "First find the total.",
            "What do the numbers add up to?",
            total,
            f"{' + '.join(map(str, xs))} = {total}.",
        ),
        ask(
            f"Now share {total} equally.",
            "What is the mean?",
            Fraction(total, n),
            f"There are {n} numbers: {total} ÷ {n} = {Fraction(total, n)}.",
            "rational",
        ),
    ]


@_walk("stats.median")
def _median(p: dict[str, Any]) -> list[Step] | None:
    xs = sorted(p["xs"])
    n = len(xs)
    lo, hi = xs[n // 2 - 1], xs[n // 2]
    if n % 2 or lo == hi or xs == p["xs"]:
        return None
    return [
        tell("The median is the middle of the values once they stand in order, smallest first."),
        ask(
            f"There are {n} values, an even number, so two share the middle: places {n // 2} and "
            f"{n // 2 + 1}. Put the values in order.",
            f"Which value is in place {n // 2}?",
            lo,
            f"In order: {', '.join(map(str, xs))}.",
        ),
        ask(
            f"Place {n // 2 + 1} has {hi}. The median lies halfway between the two.",
            "What is the median?",
            Fraction(lo + hi, 2),
            f"({lo} + {hi}) ÷ 2 = {Fraction(lo + hi, 2)}.",
            "rational",
        ),
        tell("With an odd number of values there is one middle value, and that is the median."),
    ]


@_walk("linalg.determinant")
def _det(p: dict[str, Any]) -> list[Step] | None:
    (a, b), (c, d) = p["m"]
    if 0 in (a, b, c, d) or a * d == b * c:
        return None
    return [
        tell("For a 2x2 matrix, multiply along the two diagonals and subtract."),
        ask(
            "Start with the diagonal from top left to bottom right.",
            "What is the product of its two numbers?",
            a * d,
            f"{_neg(a)} × {_neg(d)} = {a * d}.",
        ),
        ask(
            f"The other diagonal, top right and bottom left, gives {_neg(b)} × {_neg(c)} = {b * c}.",
            "What is the determinant?",
            a * d - b * c,
            f"First diagonal minus second: {a * d} - {_neg(b * c)} = {a * d - b * c}.",
        ),
        tell(
            "Its size says how much the matrix stretches areas; a negative sign means that it also "
            "flips them over."
        ),
    ]


@_walk("arith.fraction_ops")
def _fraction_ops(p: dict[str, Any]) -> list[Step] | None:
    a, b, op = _f(p["a"]), _f(p["b"]), p["op"]
    if 1 in (a.denominator, b.denominator) or a == b:
        return None
    if op in "+-":
        if a.denominator == b.denominator:
            return None
        low = math.lcm(a.denominator, b.denominator)
        ta, tb = int(a * low), int(b * low)
        result = a + b if op == "+" else a - b
        top = ta + tb if op == "+" else ta - tb
        word = "add" if op == "+" else "subtract"
        return [
            tell(
                f"You can only {word} pieces of the same size, so both fractions need the same bottom number."
            ),
            ask(
                f"The bottom numbers are {a.denominator} and {b.denominator}.",
                "What is the smallest positive number that is a multiple of both?",
                low,
                f"{low} ÷ {a.denominator} = {low // a.denominator} and {low} ÷ {b.denominator} = {low // b.denominator}.",
            ),
            ask(
                f"Written with {low} at the bottom, the fractions are {ta}/{low} and {tb}/{low}.",
                "What is the result?",
                result,
                f"{ta} {op} {tb} = {top}, so {top}/{low}"
                + (f", in lowest terms {result}." if show(result) != f"{top}/{low}" else "."),
                "rational",
            ),
        ]
    second = b if op == "*" else 1 / b
    top, bottom = a.numerator * second.numerator, a.denominator * second.denominator
    shown = f"{second.numerator}/{second.denominator}"
    result = a * second
    first = (
        "To multiply fractions, multiply the tops and multiply the bottoms."
        if op == "*"
        else f"Dividing by a fraction is the same as multiplying by it upside down: {b} becomes {shown}."
    )
    return [
        tell(first),
        ask(
            f"Now work out {a} × {shown}.",
            "What do the two top numbers multiply to?",
            top,
            f"{a.numerator} × {second.numerator} = {top}.",
        ),
        ask(
            f"The bottom numbers give {a.denominator} × {second.denominator} = {bottom}.",
            "What is the result?",
            result,
            f"{top}/{bottom}"
            + (f", in lowest terms {result}." if show(result) != f"{top}/{bottom}" else "."),
            "rational",
        ),
    ]


def walk(family: str, seed: int, had: Sequence[dict[str, Any]] = ()) -> dict[str, Any]:
    """An item and its steps, the same for the same seed; never with numbers in `had`."""
    surface, fn = WALKS[family]
    for k in range(TRIES):
        item = math_kernel.generate(family, seed + 100_003 * k, surface).as_dict()
        steps = fn(item["params"]) if item["params"] not in had else None
        if steps is not None:
            return {"version": VERSION, "item": item, "steps": steps}
    raise ValueError("no example")


def check(step: Step, answer: str) -> bool:
    """A prediction, read like any other answer (raises AnswerError when it cannot be read)."""
    expected = Fraction(step["value"])
    if step["answer_kind"] == "integer":
        try:
            return parse_int(answer) == expected
        except AnswerError:
            pass
    return rational_matches(expected, answer)
