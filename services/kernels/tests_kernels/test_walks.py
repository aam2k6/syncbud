"""Worked examples for plain Teach (FR-LOOP-3, D-130): every value is computed a second way."""

from __future__ import annotations

import itertools
import re
import statistics
from fractions import Fraction
from typing import Any

import pytest
from syncbud_kernels import math_kernel, walks
from syncbud_kernels.answers import AnswerError

F = Fraction

SEEDS = range(300)


def poly(cs: list[int], x: F) -> F:
    return sum((c * x**i for i, c in enumerate(cs)), F(0))


def second_way(family: str, p: dict[str, Any]) -> list[F]:
    """The two predictions, from the numbers of the item only, not with the walk's own sums."""
    if family == "prob.bayes":
        pr, se, fp = F(p["prior"]), F(p["sensitivity"]), F(p["false_positive"])
        return [pr - pr * (1 - se), 1 - pr * (1 - se) - (1 - pr) * (1 - fp)]
    if family == "prob.independent_events":
        a, b = F(p["a"]), F(p["b"])
        return [1 - a, 1 - a - b + a * b]
    if family == "prob.combinations":
        people = range(p["n"])
        groups = sum(1 for _ in itertools.combinations(people, p["k"]))
        orders = sum(1 for _ in itertools.permutations(range(p["k"])))
        return [F(groups * orders), F(orders)]
    if family == "prob.expected_value":
        tens = [int(F(q) * 10) for q in p["probs"]]
        rolls = [v for v, t in zip(p["values"], tens, strict=True) for _ in range(t)]
        return [F(p["values"][0] * tens[0], 10), F(sum(rolls), 10)]
    if family == "algebra.linear_equation":
        a, b, c = p["a"], p["b"], p["c"]
        x = F(c - b) / a
        assert a * x + b == c
        return [a * x, x]
    if family == "algebra.quadratic_roots":
        return [F(p["r1"] + p["r2"]), F(max(p["r1"], p["r2"]))]
    if family == "calculus.derivative_at_point":
        cs, x0, h = p["coeffs"], F(p["x0"]), F(1)
        # central differences with two step sizes are exact for a cubic (Richardson)
        d1 = (poly(cs, x0 + h) - poly(cs, x0 - h)) / (2 * h)
        d2 = (poly(cs, x0 + 2 * h) - poly(cs, x0 - 2 * h)) / (4 * h)
        return [F((len(cs) - 1) * cs[-1]), (4 * d1 - d2) / 3]
    if family == "calculus.definite_integral":
        cs = p["coeffs"]

        def area(a: int, b: int) -> F:  # Simpson's rule is exact up to cubics
            return F(b - a, 6) * (poly(cs, F(a)) + 4 * poly(cs, F(a + b, 2)) + poly(cs, F(b)))

        return [area(0, p["b"]), area(p["a"], p["b"])]
    if family == "stats.mean":
        mean = statistics.mean(map(F, p["xs"]))
        return [mean * len(p["xs"]), mean]
    if family == "stats.median":
        return [F(statistics.median_low(p["xs"])), F(statistics.median(map(F, p["xs"])))]
    if family == "linalg.determinant":
        (a, b), (c, d) = p["m"]
        # row reduction: a * (d - c/a * b)
        return [F(a * d), a * (d - F(c, a) * b)]
    a, b, op = F(p["a"]), F(p["b"]), p["op"]
    result = {"+": a + b, "-": a - b, "*": a * b, "/": a / b}[op]
    if op in "+-":
        n = next(n for n in itertools.count(1) if n % a.denominator == 0 == n % b.denominator)
        return [F(n), result]
    return [F(a.numerator * (b.numerator if op == "*" else b.denominator)), result]


def test_D_130_every_family_has_an_example() -> None:
    assert set(walks.WALKS) == set(math_kernel.FAMILIES)


@pytest.mark.parametrize("family", sorted(math_kernel.FAMILIES))
def test_FR_LOOP_3_two_predictions_and_every_value_right(family: str) -> None:
    for seed in SEEDS:
        w = walks.walk(family, seed)
        assert w == walks.walk(family, seed)
        steps, item = w["steps"], w["item"]
        asks = [s for s in steps if s["ask"]]
        assert len(asks) == 2, family
        want = second_way(family, item["params"])
        assert [F(s["value"]) for s in asks] == [F(x) for x in want], (family, item["params"])
        final = str(math_kernel.solve(item))
        last = steps[-1]["value"] or steps[-1]["say"]
        shown = {final, *(s["value"] for s in asks)}
        assert final in shown and (asks[-1]["value"] == final or final in last), (family, seed)
        for s in steps:
            for text in (s["say"], s["ask"], s["why"]):
                assert text is None or 0 < len(text) <= 280, (family, text)


@pytest.mark.parametrize("family", sorted(math_kernel.FAMILIES))
def test_FR_LOOP_3_the_answer_is_not_given_before_the_prediction(family: str) -> None:
    """The text in front of a question must not work out its answer. An equal number by chance is
    possible, so a real leak shows as a value that is there for most seeds."""
    given = [0, 0]
    for seed in SEEDS:
        asks = [s for s in walks.walk(family, seed)["steps"] if s["ask"]]
        for k, s in enumerate(asks):
            given[k] += s["value"] in re.findall(r"= (-?\d+(?:/\d+)?)(?![\d/x])", s["say"])
    assert max(given) < 0.1 * len(SEEDS), (family, given)


def test_FR_LOOP_3_a_calculation_shown_is_true() -> None:
    """Every "a op b = c" in the texts is recomputed as written."""
    sides = re.compile(
        r"((?:\(?-?\d+(?:/\d+)?\)? [×÷+-] )+\(?-?\d+(?:/\d+)?\)?) = (-?\d+(?:/\d+)?)(?![\d/x])"
    )
    seen = 0
    for family in math_kernel.FAMILIES:
        for seed in range(80):
            for s in walks.walk(family, seed)["steps"]:
                for text in filter(None, (s["say"], s["why"])):
                    for left, right in sides.findall(text):
                        if text[max(0, text.find(left) - 1)] in "(" and left.count(
                            "("
                        ) != left.count(")"):
                            continue
                        expr = re.sub(
                            r"(\d+(?:/\d+)?)", r"F('\1')", left.replace("×", "*").replace("÷", "/")
                        )
                        assert eval(expr, {"F": F}) == F(right), (family, text)  # noqa: S307
                        seen += 1
    assert seen > 1000


def test_D_130_a_prediction_is_read_like_an_answer() -> None:
    step = walks.ask("", "?", F(3, 7), "", "rational")
    assert walks.check(step, "0.429") and not walks.check(step, "3/8")
    whole = walks.ask("", "?", 12, "")
    assert walks.check(whole, "12") and not walks.check(whole, "12.5")
    with pytest.raises(AnswerError):
        walks.check(whole, "twelve")
