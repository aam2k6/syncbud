"""Check-question fairness (D-094): a question must have one right choice.

The map already stores facts as relations. When a question asks for one side of a relation
("Which character is a main character?") and another choice has the same relation (Rama, Sita),
two choices are right and the learner could be marked wrong for a right answer. No model call.
It only knows what the concept's relations say, so it does not find every unfair question.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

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
_CATCH_ALL = re.compile(r"\b(all|none|both|neither) of (the above|these)\b", re.IGNORECASE)


def catch_all(choice: str) -> bool:
    """ "All of the above": unfair beside other right choices, and only makes sense when last."""
    return _CATCH_ALL.search(choice) is not None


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
