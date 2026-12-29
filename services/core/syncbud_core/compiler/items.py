"""Check-question fairness (D-094): a question must have one right choice.

The map already stores facts as relations. When a question asks for one side of a relation
("Which character is a main character?") and another choice has the same relation (Rama, Sita),
two choices are right and the learner could be marked wrong for a right answer. No model call.
It only knows what the concept's relations say, so it does not find every unfair question.
"""

from __future__ import annotations

import ast
import operator
import re
from collections.abc import Sequence
from fractions import Fraction
from typing import Any

_STOP = frozenset(
    [
        "a",
        "an",
        "the",
        "of",
        "in",
        "on",
        "to",
        "for",
        "is",
        "are",
        "was",
        "were",
        "be",
        "by",
        "and",
        "or",
        "as",
        "with",
        "which",
        "what",
        "who",
        "whom",
        "this",
        "that",
        "these",
        "those",
        "does",
        "do",
        "did",
        "its",
        "it",
        "from",
        "at",
        "into",
    ]
)
_CATCH_ALL = re.compile(
    r"(all|none|both|neither|any) (of )?(the |these |those )?(above|options|choices|answers)"
    r"( (are|is)\b.*)?"
    r"|(all|none|both|neither|any) of (these|those|them)( (are|is)\b.*)?"
    r"|(all|none|both|neither) (are|is) (correct|true|right|false|wrong|valid)",
    re.IGNORECASE,
)
_ORDINAL = r"(first|second|third|fourth|fifth|last)"
_POSITION = re.compile(
    rf"\b{_ORDINAL} (choice|option|answer)\b|\b(choice|option) \(?([1-5]|[A-E])\b",
    re.IGNORECASE,
)
# a whole choice that points at others: "Both A and C", "B and D are correct"
_LETTERS = re.compile(r"((both|neither|only) )?[A-E] (and|or|nor|&) [A-E]( (are|is)\b.*)?", re.I)
_LABEL = re.compile(r"\(?([A-Ea-e]|[1-5])[).:] +")


def _whole(pattern: re.Pattern[str], choice: str) -> bool:
    return pattern.fullmatch(" ".join(choice.split()).rstrip(".")) is not None


def stands_out(choices: list[str], correct: int) -> bool:
    """The right choice is the single longest, which test-wise learners pick (D-105)."""
    return all(len(choices[correct]) > len(c) for k, c in enumerate(choices) if k != correct)


def catch_all(choice: str) -> bool:
    """ "All of the above": unfair beside other right choices, and only makes sense when last."""
    return _whole(_CATCH_ALL, choice)


def names_a_position(prompt: str, choices: Sequence[str], why: str) -> bool:
    """The question or its explanation points at a place in the list ("the second choice",
    "Both A and C"), so it is only right in the order it was written (D-100)."""
    texts = [prompt, why, *choices]
    return any(_POSITION.search(t) for t in texts) or any(_whole(_LETTERS, c) for c in choices)


def unlabelled(choices: Sequence[str]) -> list[str]:
    """Choices without written-in labels ("A: ...", "2) ..."), which give the old order away."""
    found = [_LABEL.match(c) for c in choices]
    labels = [m[1].lower() if m else "" for m in found]
    if labels not in (list("abcde")[: len(labels)], list("12345")[: len(labels)]):
        return list(choices)
    return [c[m.end() :] if m else c for c, m in zip(choices, found, strict=True)]


def only_letters(prompt: str, choices: Sequence[str]) -> bool:
    """The choices are "A", "B", "C" and nothing else, so nobody can answer (D-112). A question
    that names those letters itself ("sides a, b and c") is a real one."""
    got = [c.strip().rstrip(".)").lower() for c in choices]
    if sorted(got) != list("abcde")[: len(got)]:
        return False
    return not re.search(r"\b[b-e]\b", prompt, re.IGNORECASE)


def _number(text: str) -> Fraction | None:
    text = text.strip()
    return Fraction(text) if re.fullmatch(r"-?\d{1,9}(\.\d{1,6})?", text) else None


def same_number_once(choices: Sequence[str], correct: int) -> tuple[list[str], int]:
    """ "5" beside "5.0" is one answer offered twice: the first stays, and it is the right one if
    either was (D-112)."""
    kept: list[str] = []
    at: dict[Fraction, int] = {}
    now = correct
    for k, c in enumerate(choices):
        n = _number(c)
        if n is not None and n in at:
            if k == correct:
                now = at[n]
            continue
        if n is not None:
            at[n] = len(kept)
        if k == correct:
            now = len(kept)
        kept.append(c)
    return kept, now


_TIMES = "\u00d7\u00b7"  # the multiplication signs models write
_SUM = rf"[\d\s()+*^{_TIMES}-]+?"
_ASK = r"(?:what is|what does|calculate|compute|find)(?: the (?:result|value|remainder) of)?"
_MOD = re.compile(rf"{_ASK} (?P<a>{_SUM}) mod (?P<m>\d{{1,6}})(?: give| equal)?", re.I)
_REMAINDER = re.compile(
    r"what is the remainder when (?P<a>\d{1,9}) is divided by (?P<m>\d{1,6})", re.I
)
# Only these wordings, with nothing extra: "9 elements", "rounding up" or a minus sign must not
# be read as a plain start and end.
_LIST = r"an? (?:list|array)"
_RANGES = (
    r"from index (\d{1,6}) to (?:index )?(\d{1,6})",
    r"with start index (\d{1,6}) and end index (\d{1,6})",
    r"(?:that )?starts at index (\d{1,6}) and ends at index (\d{1,6})",
)
_MIDDLES = [
    re.compile(form, re.I)
    for r in _RANGES
    for form in (
        rf"what is the middle index of {_LIST} {r}",
        rf"(?:for|if|in) {_LIST} {r}, what is the middle index",
    )
]
_POINT = r"\((-?\d{1,6}), ?(-?\d{1,6})\)"
_THROUGH = (
    r"what is the slope of the line (?:(?:passing |going )?through|between|joining|connecting)"
)
_SLOPES = [
    re.compile(rf"{_THROUGH} (?:the )?(?:points )?{_POINT} and {_POINT}", re.I),
    re.compile(
        rf"if (?:point )?[A-Z] is {_POINT} and (?:point )?[A-Z] is {_POINT}, {_THROUGH} them", re.I
    ),
]


def _match(forms: Sequence[re.Pattern[str]], text: str) -> list[int] | None:
    found = next((m for f in forms if (m := f.fullmatch(text))), None)
    return [int(x) for x in found.groups()] if found else None


def _signed(n: int) -> str:
    return f"({n})" if n < 0 else str(n)


_OPS: dict[type, Any] = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}


def _value(node: ast.AST) -> int:
    if isinstance(node, ast.Constant) and isinstance(node.value, int):
        return node.value
    if isinstance(node, ast.BinOp):
        a, b = _value(node.left), _value(node.right)
        if isinstance(node.op, ast.Pow) and abs(a) <= 1000 and 0 <= b <= 50:
            return int(a**b)
        if type(node.op) in _OPS:
            return int(_OPS[type(node.op)](a, b))
    raise ValueError("not a simple sum")


def worked_out(prompt: str) -> tuple[Fraction, str] | None:
    """The exact answer to a plain calculation, with one line that shows it, or None (D-112).

    The small model marks many of these wrong ("10 mod 3" as 2). Code decides them, never the
    model. Only whole questions of a known form count; anything else is left alone."""
    text = " ".join(prompt.split()).rstrip("?. ")
    if m := _REMAINDER.fullmatch(text) or _MOD.fullmatch(text):
        shown, by = m["a"].strip(), int(m["m"])
        # "8 + 6 mod 7" can be read two ways; with brackets, or a product, it cannot
        bare = re.sub(r"\([^()]*\)", "", shown)
        if by == 0 or re.search(r"[+-]", bare):
            return None
        try:
            left = _value(
                ast.parse(re.sub(f"[{_TIMES}]", "*", shown).replace("^", "**"), "", "eval").body
            )
        except (SyntaxError, ValueError, RecursionError):
            return None
        if left < 0:  # textbooks and programming languages disagree
            return None
        return Fraction(left % by), f"{shown} mod {by} = {left % by}."
    if ends := _match(_MIDDLES, text):
        low, high = ends
        if low > high:
            return None
        mid = (low + high) // 2
        rounded = ", rounded down to a whole index," if (low + high) % 2 else ""
        return Fraction(mid), f"({low} + {high}) / 2{rounded} is {mid}."
    if points := _match(_SLOPES, text):
        x1, y1, x2, y2 = points
        if x1 == x2:
            return None
        rise, run = f"{y2} - {_signed(y1)}", f"{x2} - {_signed(x1)}"
        slope = Fraction(y2 - y1, x2 - x1)
        return slope, f"The slope is ({rise}) / ({run}) = {float(slope):g}."
    return None


def right_choice(prompt: str, choices: Sequence[str]) -> tuple[int | None, str] | None:
    """For a calculation: the index of the right choice (None: it is not offered) and why.
    None when the question is no plain calculation or a choice is no plain number."""
    numbers = [_number(c) for c in choices]
    found = worked_out(prompt)
    if found is None or None in numbers:
        return None
    if found[0] in numbers:
        return numbers.index(found[0]), found[1]
    if any(abs(n - found[0]) < Fraction(1, 20) for n in numbers if n is not None):
        return None  # a rounded answer (0.33 for 1/3) is offered: left as written
    return None, found[1]


# "Which is NOT ...": there the other choices are meant to fit the relation
_NEGATED = re.compile(
    r"\b(not|never|except|incorrect|false|wrong|misconception|mistake|confus\w*)\b", re.IGNORECASE
)
ASKED = 0.75  # share of the relation's words the question must contain to be asking about it

Triple = tuple[str, str, str]  # subject, relation, object


def _words(text: str) -> frozenset[str]:
    found = re.findall(r"\w+", text.lower())
    return frozenset(re.sub(r"(ing|ed|es|s)$", "", x) for x in found) - _STOP


def also_right(
    prompt: str, choices: Sequence[str], correct: int, relations: Sequence[Triple]
) -> str | None:
    """Another choice that the concept's own relations make as right as the keyed one."""
    if _NEGATED.search(prompt):
        return None
    asked, right = _words(prompt), _words(choices[correct])
    if not right:
        return None
    others = [c for k, c in enumerate(choices) if k != correct]
    for side, rest in ((0, 2), (2, 0)):  # the answer is the subject, or the object
        for r in relations:
            about = _words(r[1]) | _words(r[rest])
            if _words(r[side]) != right or len(about & asked) < ASKED * max(1, len(about)):
                continue
            same = {
                _words(s[side])
                for s in relations
                if _words(s[1]) == _words(r[1]) and _words(s[rest]) == _words(r[rest])
            }
            for c in others:
                if _words(c) in same:
                    return c
    return None
