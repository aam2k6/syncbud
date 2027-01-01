"""`math` kernel (FR-KER-1, FR-KER-3): exact item generation and checking.

Every family is deterministic in (seed, surface). Answers are computed with SymPy and
`fractions.Fraction`, never by an LLM. `surface` picks a different wording and notation so
Transfer items vary (FR-LOOP-8). Prompts stay under 280 characters (FR-UI-7).
"""

from __future__ import annotations

import random
import re
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import sympy as sp

from .answers import AnswerError, parse_int, parse_rational, rational_matches, show

SURFACES = 3


@dataclass(frozen=True, slots=True)
class MathItem:
    family: str
    seed: int
    surface: int
    prompt: str
    tex: str | None
    answer_kind: str  # "rational" | "integer"
    params: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "kernel": "math",
            "family": self.family,
            "seed": self.seed,
            "surface": self.surface,
            "prompt": self.prompt,
            "tex": self.tex,
            "code": None,
            "answer_kind": self.answer_kind,
            "choices": None,
            "params": self.params,
        }


Generator = Callable[[random.Random, int], tuple[str, str | None, str, dict[str, Any]]]
Solver = Callable[[dict[str, Any]], Fraction]
FAMILIES: dict[str, tuple[Generator, Solver]] = {}


def family(name: str, solver: Solver) -> Callable[[Generator], Generator]:
    def register(fn: Generator) -> Generator:
        FAMILIES[name] = (fn, solver)
        return fn

    return register


def _f(x: str) -> Fraction:
    return Fraction(x)


def _tex(q: Fraction) -> str:
    return (
        str(q.numerator) if q.denominator == 1 else rf"\tfrac{{{q.numerator}}}{{{q.denominator}}}"
    )


# ---- probability -------------------------------------------------------------------------


def _bayes(p: dict[str, Any]) -> Fraction:
    prior, sens, fpr = _f(p["prior"]), _f(p["sensitivity"]), _f(p["false_positive"])
    return (sens * prior) / (sens * prior + fpr * (1 - prior))


@family("prob.bayes", _bayes)
def _gen_bayes(rng: random.Random, surface: int) -> tuple[str, str | None, str, dict[str, Any]]:
    prior = rng.choice(["1/100", "1/50", "1/20", "1/10", "1/5"])
    sens = rng.choice(["9/10", "19/20", "4/5", "3/4"])
    fpr = rng.choice(["1/10", "1/20", "1/50", "1/5"])
    pr, se, fp = (_f(x) for x in (prior, sens, fpr))
    prompts = [
        f"A disease affects {_pct(pr)} of people. A test detects it {_pct(se)} of the time and gives a "
        f"false positive {_pct(fp)} of the time. A person tests positive. What is the probability "
        "they have the disease?",
        f"{_pct(pr)} of emails are spam. A filter flags {_pct(se)} of spam and {_pct(fp)} of "
        "normal emails. An email is flagged. What is the probability it is spam?",
        f"P(A) = {pr}, P(B | A) = {se} and P(B | not A) = {fp}. Find P(A | B).",
    ]
    tex = (
        rf"P(A)={_tex(pr)},\;P(B\mid A)={_tex(se)},\;P(B\mid\neg A)={_tex(fp)}"
        if surface == 2
        else None
    )
    return (
        prompts[surface],
        tex,
        "rational",
        {"prior": prior, "sensitivity": sens, "false_positive": fpr},
    )


def _pct(q: Fraction) -> str:
    v = q * 100
    return f"{v.numerator}%" if v.denominator == 1 else f"{float(v):g}%"


def _independent(p: dict[str, Any]) -> Fraction:
    a, b = _f(p["a"]), _f(p["b"])
    return a * b if p["ask"] == "both" else 1 - (1 - a) * (1 - b)


@family("prob.independent_events", _independent)
def _gen_independent(
    rng: random.Random, surface: int
) -> tuple[str, str | None, str, dict[str, Any]]:
    a = Fraction(rng.randint(1, 5), 6)
    b = Fraction(rng.randint(1, 9), 10)
    ask = rng.choice(["both", "at_least_one"])
    what = "both happen" if ask == "both" else "at least one happens"
    prompts = [
        f"Two independent machines fail with probabilities {a} and {b}. What is the probability that {what.replace('happen', 'fail').replace('happens', 'fails')}?",
        f"You roll a die (success with probability {a}) and spin a spinner (success with probability {b}), independently. What is the probability that {what}?",
        f"A and B are independent with P(A) = {a} and P(B) = {b}. Find the probability that {what}.",
    ]
    return prompts[surface], None, "rational", {"a": str(a), "b": str(b), "ask": ask}


def _combinations(p: dict[str, Any]) -> Fraction:
    return Fraction(int(sp.binomial(p["n"], p["k"])))


@family("prob.combinations", _combinations)
def _gen_combinations(
    rng: random.Random, surface: int
) -> tuple[str, str | None, str, dict[str, Any]]:
    n = rng.randint(5, 12)
    k = rng.randint(2, min(5, n - 1))
    prompts = [
        f"How many different committees of {k} people can be chosen from {n} people?",
        f"A playlist shuffle picks {k} songs out of {n}, ignoring order. How many different sets of songs are possible?",
        f"Compute the binomial coefficient C({n}, {k}).",
    ]
    tex = rf"\binom{{{n}}}{{{k}}}" if surface == 2 else None
    return prompts[surface], tex, "integer", {"n": n, "k": k}


def _expected(p: dict[str, Any]) -> Fraction:
    return sum(
        (Fraction(v) * _f(q) for v, q in zip(p["values"], p["probs"], strict=True)), Fraction(0)
    )


@family("prob.expected_value", _expected)
def _gen_expected(rng: random.Random, surface: int) -> tuple[str, str | None, str, dict[str, Any]]:
    values = rng.sample(range(-5, 20), 3)
    cuts = sorted(rng.sample(range(1, 10), 2))
    probs = [Fraction(cuts[0], 10), Fraction(cuts[1] - cuts[0], 10), Fraction(10 - cuts[1], 10)]
    pairs = ", ".join(f"{v} with probability {q}" for v, q in zip(values, probs, strict=True))
    prompts = [
        f"A game pays {pairs}. What is the expected payout?",
        f"A random variable X takes the values {pairs}. Find E[X].",
        f"A spinner lands on {pairs} (points). What is the average score per spin in the long run?",
    ]
    return prompts[surface], None, "rational", {"values": values, "probs": [str(q) for q in probs]}


# ---- algebra and calculus ----------------------------------------------------------------

X = sp.Symbol("x")


def _linear(p: dict[str, Any]) -> Fraction:
    return Fraction(p["c"] - p["b"], p["a"])


@family("algebra.linear_equation", _linear)
def _gen_linear(rng: random.Random, surface: int) -> tuple[str, str | None, str, dict[str, Any]]:
    a = rng.choice([2, 3, 4, 5, 6, 7, -2, -3])
    b = rng.randint(-9, 9)
    c = rng.randint(-20, 20)
    eq = f"{a}x {'+' if b >= 0 else '-'} {abs(b)} = {c}"
    prompts = [
        f"Solve for x: {eq}.",
        f"In a number puzzle, {a} times a number, then {'add' if b >= 0 else 'subtract'} {abs(b)}, gives {c}. What is the number?",
        "Find x so that the equation below holds.",
    ]
    tex = rf"{a}x {'+' if b >= 0 else '-'} {abs(b)} = {c}" if surface == 2 else None
    return prompts[surface], tex, "rational", {"a": a, "b": b, "c": c}


def _quadratic(p: dict[str, Any]) -> Fraction:
    roots = sp.solve(sp.expand((X - p["r1"]) * (X - p["r2"])), X)
    return Fraction(int(max(roots)))


@family("algebra.quadratic_roots", _quadratic)
def _gen_quadratic(rng: random.Random, surface: int) -> tuple[str, str | None, str, dict[str, Any]]:
    r1, r2 = sorted(rng.sample(range(-9, 10), 2))  # one form per equation (repeats, D-102)
    poly = sp.expand((X - r1) * (X - r2))
    prompts = [
        f"Find the larger root of {_plain(poly)} = 0.",
        f"A ball's height is zero when {_plain(poly)} = 0. What is the larger value of x?",
        "What is the larger solution of the equation below?",
    ]
    tex = sp.latex(poly) + " = 0" if surface == 2 else None
    return prompts[surface], tex, "integer", {"r1": r1, "r2": r2}


_SUPER = str.maketrans("0123456789", "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079")


def _plain(e: sp.Expr) -> str:
    """A polynomial as a learner writes it: 4x\u00b3 - 2x, not 4*x**3 - 2*x."""
    s = re.sub(r"\*\*(\d+)", lambda m: m.group(1).translate(_SUPER), sp.sstr(e))
    return s.replace("*", "")


def _poly(coeffs: list[int]) -> sp.Expr:
    return sum((c * X**i for i, c in enumerate(coeffs)), sp.Integer(0))


def _derivative(p: dict[str, Any]) -> Fraction:
    value = sp.diff(_poly(p["coeffs"]), X).subs(X, sp.Rational(p["x0"]))
    return Fraction(str(sp.nsimplify(value)))


@family("calculus.derivative_at_point", _derivative)
def _gen_derivative(
    rng: random.Random, surface: int
) -> tuple[str, str | None, str, dict[str, Any]]:
    coeffs = [rng.randint(-5, 5) for _ in range(rng.randint(3, 4))]
    coeffs[-1] = coeffs[-1] or 1
    x0 = rng.randint(-3, 3)
    f = _poly(coeffs)
    prompts = [
        f"Let f(x) = {_plain(f)}. Find f'({x0}).",
        f"A position is s(t) = {_plain(f.subs(X, sp.Symbol('t')))}. What is the velocity at t = {x0}?",
        f"Find the slope of the tangent to the curve below at x = {x0}.",
    ]
    tex = "f(x) = " + sp.latex(f) if surface == 2 else None
    return prompts[surface], tex, "rational", {"coeffs": coeffs, "x0": x0}


def _integral(p: dict[str, Any]) -> Fraction:
    value = sp.integrate(_poly(p["coeffs"]), (X, p["a"], p["b"]))
    return Fraction(str(sp.nsimplify(value)))


@family("calculus.definite_integral", _integral)
def _gen_integral(rng: random.Random, surface: int) -> tuple[str, str | None, str, dict[str, Any]]:
    coeffs = [rng.randint(-4, 6) for _ in range(rng.randint(2, 3))]
    coeffs[-1] = coeffs[-1] or 1
    a = rng.randint(-2, 1)
    b = a + rng.randint(1, 3)
    f = _poly(coeffs)
    prompts = [
        f"Compute the integral of {_plain(f)} from x = {a} to x = {b}.",
        f"A rate of flow is r(t) = {_plain(f.subs(X, sp.Symbol('t')))}. How much flows between t = {a} and t = {b}?",
        "Evaluate the definite integral below.",
    ]
    tex = rf"\int_{{{a}}}^{{{b}}} \left({sp.latex(f)}\right)\,dx" if surface == 2 else None
    return prompts[surface], tex, "rational", {"coeffs": coeffs, "a": a, "b": b}


# ---- statistics, linear algebra, arithmetic ----------------------------------------------


def _mean(p: dict[str, Any]) -> Fraction:
    return Fraction(sum(p["xs"]), len(p["xs"]))


@family("stats.mean", _mean)
def _gen_mean(rng: random.Random, surface: int) -> tuple[str, str | None, str, dict[str, Any]]:
    xs = [rng.randint(0, 30) for _ in range(rng.randint(4, 7))]
    shown = ", ".join(map(str, xs))
    prompts = [
        f"Find the mean of: {shown}.",
        f"A player scored {shown} points in their last games. What is their average score?",
        f"What is the arithmetic mean of the data set {{{shown}}}?",
    ]
    return prompts[surface], None, "rational", {"xs": xs}


def _median(p: dict[str, Any]) -> Fraction:
    xs = sorted(p["xs"])
    n = len(xs)
    return Fraction(xs[n // 2]) if n % 2 else Fraction(xs[n // 2 - 1] + xs[n // 2], 2)


@family("stats.median", _median)
def _gen_median(rng: random.Random, surface: int) -> tuple[str, str | None, str, dict[str, Any]]:
    xs = [rng.randint(0, 50) for _ in range(rng.randint(5, 8))]
    shown = ", ".join(map(str, xs))
    prompts = [
        f"Find the median of: {shown}.",
        f"Commute times in minutes were {shown}. What is the median commute?",
        f"What is the median of the data set {{{shown}}}?",
    ]
    return prompts[surface], None, "rational", {"xs": xs}


def _det(p: dict[str, Any]) -> Fraction:
    return Fraction(int(sp.Matrix(p["m"]).det()))


@family("linalg.determinant", _det)
def _gen_det(rng: random.Random, surface: int) -> tuple[str, str | None, str, dict[str, Any]]:
    n = 2 if surface != 2 else 3
    m = [[rng.randint(-5, 5) for _ in range(n)] for _ in range(n)]
    rows = "; ".join(" ".join(map(str, r)) for r in m)
    prompts = [
        f"Find the determinant of the 2x2 matrix with rows [{rows}].",
        f"A linear map scales areas by its determinant. The matrix has rows [{rows}]. By what signed factor does it scale area?",
        "Find the determinant of the matrix below.",
    ]
    tex = sp.latex(sp.Matrix(m)) if surface == 2 else None
    return prompts[surface], tex, "integer", {"m": m}


def _fraction_ops(p: dict[str, Any]) -> Fraction:
    a, b = _f(p["a"]), _f(p["b"])
    return {"+": a + b, "-": a - b, "*": a * b, "/": a / b}[p["op"]]


@family("arith.fraction_ops", _fraction_ops)
def _gen_fraction_ops(
    rng: random.Random, surface: int
) -> tuple[str, str | None, str, dict[str, Any]]:
    a = Fraction(rng.randint(1, 9), rng.randint(2, 12))
    b = Fraction(rng.randint(1, 9), rng.randint(2, 12))
    op = rng.choice(["+", "-", "*", "/"])
    # "8/11 / 2/5" can be read in two ways
    left, right = (f"({q})" if op == "/" and q.denominator > 1 else str(q) for q in (a, b))
    word = {"+": "plus", "-": "minus", "*": "times", "/": "divided by"}[op]
    prompts = [
        f"Compute {left} {op} {right} as a fraction in lowest terms.",
        f"What is {a} {word} {b}?",
        "Simplify the expression below.",
    ]
    tex = (
        rf"{_tex(a)} {dict(zip('+-*/', ['+', '-', r'\times', r'\div'], strict=True))[op]} {_tex(b)}"
        if surface == 2
        else None
    )
    return prompts[surface], tex, "rational", {"a": str(a), "b": str(b), "op": op}


# ---- kernel interface (FR-KER-1) ---------------------------------------------------------


class UnknownFamilyError(KeyError):
    pass


def generate(family_name: str, seed: int, surface: int) -> MathItem:
    if family_name not in FAMILIES:
        raise UnknownFamilyError(family_name)
    gen, _ = FAMILIES[family_name]
    s = surface % SURFACES
    prompt, tex, kind, params = gen(random.Random(f"{family_name}:{seed}"), s)
    return MathItem(family_name, seed, s, prompt, tex, kind, params)


def solve(item: dict[str, Any]) -> Fraction:
    _, solver = FAMILIES[item["family"]]
    return solver(item["params"])


def check(item: dict[str, Any], answer: str) -> dict[str, Any]:
    expected = solve(item)
    if item["answer_kind"] == "integer":
        try:
            correct = parse_int(answer) == expected
        except AnswerError:
            try:  # "2.5" is readable: a wrong answer, not one to ask again
                correct = parse_rational(answer)[0] == expected
            except AnswerError:
                raise AnswerError("Type a whole number.") from None
    else:
        correct = rational_matches(expected, answer)
    msg = "Correct." if correct else "Not quite. Compare your steps with the exact answer."
    return _verdict(correct, msg, expected)


def _verdict(correct: bool, explanation: str, expected: Fraction) -> dict[str, Any]:
    return {
        "correct": correct,
        "score": 1.0 if correct else 0.0,
        "explanation": explanation,
        "expected": show(expected),
        "judged": False,
    }
