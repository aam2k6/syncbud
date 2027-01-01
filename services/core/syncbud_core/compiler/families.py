"""Which concepts may use a math kernel family (D-108).

The kernel proves that an answer to an exercise is right, never that the exercise is about the
concept. The local model gives families to ideas they do not fit ("Mantle Convection" solved as
a linear equation), and a learner would be marked as understanding it. So a family counts only
when the concept's whole name is that topic. One word in the name is not enough: "Plant Roots",
"Cell Differentiation" and "Average Velocity" are other subjects. The rest get quiz questions.
"""

from __future__ import annotations

import re

# Raise when code changes what a finished map holds: seed maps made under older rules are compiled
# again. 2: the recovery step is off (D-113) and code decides plain calculations (D-112).
RULES = 2

_BEFORE = (
    r"(?:(?:the|a|an|basic|simple|calculating|computing|finding|evaluating|using|applying|"
    r"understanding|definition of|introduction to|probability of|multiplication rule for|sample|"
    r"arithmetic|population) )*"
)
_AFTER = (
    r"(?: (?:formula|rule|theorem|definition|basics|calculation|update|probability|probabilities|"
    r"at a point|as a limit|as slope|(?:of|for) (?:a |an |the |two )?(?:\d ?[x\u00d7] ?\d )?"
    r"(?:matrix|function|data ?set|random variable|quadratic(?: equation| function)?|polynomial|"
    r"list|sample|curve|events)))*"
)
_TOPICS: dict[str, str] = {
    "prob.bayes": r"bayes(?:['\u2019]s?|ian)?(?: theorem| rule| formula| update)"
    r"|posterior(?: probability| update)",
    "prob.independent_events": r"independent events?|independence of events"
    r"|statistical independence",
    "prob.combinations": r"combinations?(?: without repetition)?|counting combinations"
    r"|binomial coefficients?|n choose k",
    "prob.expected_value": r"expected (?:values?|payouts?|payoffs?|winnings)"
    r"|expectation(?= of a random)",
    "algebra.linear_equation": r"solv(?:e|ing) (?:a |simple |one variable |one step )?linear "
    r"equations?|(?:one|two|multi) step equations?|linear equations? in one (?:variable|unknown)",
    "algebra.quadratic_roots": r"quadratic (?:formula|equations?|roots)"
    r"|(?:roots|zeros|zeroes)(?= of a quadratic)|solv(?:e|ing) quadratics?(?: equations?)?"
    r"|factor(?:ing|ising|izing) quadratics?",
    "calculus.derivative_at_point": r"derivatives?|differentiation(?: rules)?"
    r"|(?:slope of (?:the |a )?)?tangent lines?(?: slope)?",
    "calculus.definite_integral": r"definite (?:integrals?|integration)|area under (?:a|the) curve",
    "stats.mean": r"mean|averages?",
    "stats.median": r"medians?",
    "linalg.determinant": r"(?:matrix )?determinants?",
    "arith.fraction_ops": r"(?:add|subtract|multiply|divide|adding|subtracting|multiplying|dividing)"
    r"(?: and (?:subtracting|dividing))? (?:unlike |like )?fractions?(?: with .* denominators)?"
    r"|(?:addition|subtraction|multiplication|division) of fractions"
    r"|fractions? (?:addition|subtraction|multiplication|division|arithmetic|operations)"
    r"|operations (?:on|with) fractions",
}
_FITS = {k: re.compile(f"{_BEFORE}(?:{v}){_AFTER}", re.I) for k, v in _TOPICS.items()}


def family_fits(family: str, label: str) -> bool:
    """True when the concept's name is the topic that this family's exercises practise."""
    rx = _FITS.get(family)
    return rx is not None and bool(rx.fullmatch(re.sub(r"[-\s]+", " ", label).strip()))
