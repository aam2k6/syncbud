"""Safe parsing of learner answers. Learner text is data: nothing here evaluates code.

Rationals accept `3/7`, `-2`, `0.4286`, `42.9%` and `1 2/3`. Decimals count as correct when
they round to the exact answer at the precision the learner typed (at least 3 significant
digits), because learners rarely type long fractions.
JSON answers (code-kernel output prediction) use `json.loads`, then `ast.literal_eval` for
Python-style literals such as `(1, 2)` or `True`. Both are safe: neither runs code.
"""

from __future__ import annotations

import ast
import json
import re
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Any

_MIXED = re.compile(r"^\s*(-?\d+)\s+(\d+)\s*/\s*(\d+)\s*$")
_FRACTION = re.compile(r"^\s*(-?\d+)\s*/\s*(-?\d+)\s*$")
_DECIMAL = re.compile(r"^\s*(-?\d*\.?\d+)\s*(%?)\s*$")
MAX_LEN = 500


class AnswerError(ValueError):
    """The answer could not be parsed. The message is safe to show to the learner."""


def parse_rational(text: str) -> tuple[Fraction, int | None]:
    """Return (value, decimals typed) where decimals is None for exact input."""
    s = text.strip().replace("\u2212", "-").replace(" ", " ")
    if not s or len(s) > MAX_LEN:
        raise AnswerError("Type a number, for example 3/7 or 0.429.")
    if m := _MIXED.match(s):
        whole, num, den = (int(g) for g in m.groups())
        if den == 0:
            raise AnswerError("The denominator cannot be zero.")
        sign = -1 if s.startswith("-") else 1  # "-0 1/2" is minus a half
        return Fraction(whole) + sign * Fraction(num, den), None
    if m := _FRACTION.match(s):
        num, den = int(m.group(1)), int(m.group(2))
        if den == 0:
            raise AnswerError("The denominator cannot be zero.")
        return Fraction(num, den), None
    if m := _DECIMAL.match(s):
        raw, pct = m.groups()
        try:
            value = Fraction(Decimal(raw))
        except InvalidOperation as exc:  # pragma: no cover - regex already guards
            raise AnswerError("Type a number, for example 3/7 or 0.429.") from exc
        decimals = len(raw.split(".")[1]) if "." in raw else None
        if pct:
            value /= 100
            decimals = (decimals or 0) + 2
        return value, decimals
    raise AnswerError("Type a number, for example 3/7 or 0.429.")


def rational_matches(expected: Fraction, text: str) -> bool:
    value, decimals = parse_rational(text)
    if value == expected:
        return True
    if decimals is None:
        return False
    # Decimal input: accept if it equals the exact answer rounded to the typed precision and
    # carries at least 3 significant digits.
    tolerance = Fraction(1, 2 * 10**decimals)
    return abs(value - expected) <= tolerance and _significant(value, decimals) >= 3


def _significant(value: Fraction, decimals: int) -> int:
    scaled = abs(round(value * 10**decimals))
    return len(str(scaled)) if scaled else 0


def parse_int(text: str) -> int:
    s = text.strip().replace("\u2212", "-").replace(",", "")
    if not re.fullmatch(r"-?\d{1,30}", s):
        raise AnswerError("Type a whole number.")
    return int(s)


def parse_literal(text: str) -> Any:
    s = text.strip()
    if not s or len(s) > MAX_LEN:
        raise AnswerError("Type a value, for example 3, [1, 2] or 'abc'.")
    try:
        return normalise(json.loads(s))
    except (ValueError, RecursionError):
        pass
    try:
        return normalise(ast.literal_eval(s))
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError) as exc:
        raise AnswerError("Type a value, for example 3, [1, 2] or 'abc'.") from exc


def same(a: Any, b: Any) -> bool:
    """Equal normalised values, where True is not 1 (Python says `True == 1`)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(v, b[k]) for k, v in a.items())
    return bool(a == b)


def normalise(value: Any) -> Any:
    """Make Python values comparable with JSON results: tuples become lists, etc."""
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else round(value, 9)
    if isinstance(value, (list, tuple)):
        return [normalise(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted((normalise(v) for v in value), key=repr)
    if isinstance(value, dict):
        return {str(k): normalise(v) for k, v in value.items()}
    return repr(value)


def show(value: Fraction | int | Any) -> str:
    if isinstance(value, Fraction):
        return (
            str(value.numerator)
            if value.denominator == 1
            else f"{value.numerator}/{value.denominator}"
        )
    if isinstance(value, str):
        return json.dumps(value)
    return json.dumps(value) if not isinstance(value, int) else str(value)
