"""Which concepts may use a math kernel family (D-108).

The kernel proves that an answer to an exercise is right, never that the exercise is about the
concept. The local model gives families to ideas they do not fit ("Mantle Convection" solved as
a linear equation), and a learner would be marked as understanding it. So a family counts only
when the concept's own name says it; every other concept gets quiz questions.
"""

from __future__ import annotations

import re

_NAMES: dict[str, str] = {
    "prob.bayes": r"bayes\w*|posterior",
    "prob.independent_events": r"independent (events?|probabilit\w+)|independence",
    "prob.combinations": r"combinations?|binomial coefficients?|n choose k",
    "prob.expected_value": r"expected (value|payout|payoff|winnings)|expectation",
    "algebra.linear_equation": r"(solving|solve|solution of|solutions of) (\w+[ -])?linear equations?"
    r"|(one|two)-step equations?|linear equations? in one variable",
    "algebra.quadratic_roots": r"quadratic formula|roots?|zeros|(solving|solve) (\w+ )?quadratics?( equations?)?",
    "calculus.derivative_at_point": r"derivatives?|differentiation|tangent lines?",
    "calculus.definite_integral": r"definite integrals?|area under (a|the) curve",
    "stats.mean": r"(arithmetic |sample |population )?mean|averages?",
    "stats.median": r"medians?",
    "linalg.determinant": r"determinants?",
    "arith.fraction_ops": r"(adding|subtracting|multiplying|dividing|operations (on|with)|arithmetic (of|with)) (\w+ )?fractions?"
    r"|fractions? (addition|subtraction|multiplication|division|arithmetic|operations)",
}
# names in which the word means something else ("root node", "average case", "mean reversion")
_NOT = re.compile(
    r"\b(root (node|cause|word|directory)|square roots?|roots? of (a |the )?tree|average[- ]case|"
    r"mean (value theorem|reversion|squared?|absolute)|(definition|history|meaning|proof|types?) of|"
    r"(partial|financial) derivatives?|(misconception|limitation|assumption|application|interpretation)s?)\b",
    re.I,
)
_FITS = {k: re.compile(rf"\b(?:{v})\b", re.I) for k, v in _NAMES.items()}


def family_fits(family: str, label: str) -> bool:
    """True when the concept's name says that it is what this family's exercises practise."""
    rx = _FITS.get(family)
    return rx is not None and bool(rx.search(label)) and not _NOT.search(label)
