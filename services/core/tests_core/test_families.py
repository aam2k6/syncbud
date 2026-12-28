"""D-108: a maths exercise is used only for a concept that is its topic."""

from __future__ import annotations

import dataclasses
import uuid
from typing import Any, cast

import pytest
from syncbud_core.compiler.families import _FITS, family_fits
from syncbud_core.compiler.pipeline import compile_aim
from syncbud_core.learning import oracle_of
from syncbud_core.testing import FakeLLM
from syncbud_schemas._schema_files import load_schema

from .test_audit_fixes import concept, loop_with, open_id
from .test_compiler import deps

FITS = {
    "prob.bayes": ["Bayes' Theorem Formula", "Bayes\u2019 Theorem", "Posterior Probability"],
    "prob.expected_value": ["Expected Value", "Calculating Expected Values"],
    "prob.independent_events": ["Independent Events", "Independent-Events"],
    "prob.combinations": ["Combinations", "Binomial Coefficient"],
    "algebra.linear_equation": ["Solving Linear Equations", "Two Step Equations"],
    "algebra.quadratic_roots": ["Quadratic Formula", "Factoring Quadratics"],
    "calculus.derivative_at_point": ["Derivative at a Point", "Definition of the Derivative"],
    "calculus.definite_integral": ["Definite Integral", "Area Under a Curve"],
    "stats.mean": ["The Mean", "Mean of a Data Set"],
    "stats.median": ["Median"],
    "linalg.determinant": ["Determinant of a Matrix"],
    "arith.fraction_ops": ["Adding Fractions", "Division of Fractions"],
}
MISFITS = {  # the first in some rows come from maps the local model made
    "prob.bayes": ["Prior Probability", "Naive Bayes Classifier", "Posterior Pituitary"],
    "prob.expected_value": ["Inflation Expectation", "Expectation Maximization"],
    "prob.independent_events": ["Conditional Probability", "Declaration of Independence"],
    "prob.combinations": ["Joint Probability", "Linear Combinations", "Combination Therapy"],
    "algebra.linear_equation": ["Mantle Convection", "Solving Linear Equations in Two Variables"],
    "algebra.quadratic_roots": ["Comparing Growth Rates", "Plant Roots", "Root Node", "Cube Root"],
    "calculus.derivative_at_point": ["Exponential Growth Pattern", "Cell Differentiation"],
    "calculus.definite_integral": ["Future Value Calculation", "ROC Area Under the Curve"],
    "stats.mean": ["R-Squared Value", "Average Velocity", "Average-Case Time", "Geometric Mean"],
    "stats.median": ["Median Nerve", "Median Voter Theorem"],
    "linalg.determinant": ["Page Table", "Social Determinants of Health"],
    "arith.fraction_ops": ["Middle Index", "Adding Partial Fractions"],
    "no.such_family": ["Derivatives"],
}


@pytest.mark.parametrize(("family", "label"), [(f, x) for f, xs in FITS.items() for x in xs])
def test_D_108_a_family_fits_its_own_topic(family: str, label: str) -> None:
    assert family_fits(family, label)


@pytest.mark.parametrize(("family", "label"), [(f, x) for f, xs in MISFITS.items() for x in xs])
def test_D_108_a_family_never_covers_another_idea(family: str, label: str) -> None:
    assert not family_fits(family, label)


def test_D_108_every_family_the_schema_allows_has_a_rule() -> None:
    item = load_schema("compiler/ConceptDetails.json")["properties"]["concepts"]["items"]
    enum = item["properties"]["math_family"]["anyOf"][0]["enum"]
    assert set(enum) == set(_FITS) == set(FITS)


async def test_D_108_a_misfit_gets_quiz_questions_in_the_map(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import syncbud_core.testing as fakes

    skeleton = {
        **fakes.SKELETON,
        "concepts": [
            {**c, "label": "Mantle Convection"} if k == 4 else c
            for k, c in enumerate(cast(list[dict[str, Any]], fakes.SKELETON["concepts"]))
        ],
    }
    monkeypatch.setattr(fakes, "SKELETON", skeleton)
    res = await compile_aim(deps(FakeLLM()), "Understand Bayes' theorem")
    assert res.status == "ready" and res.graph is not None
    nid = next(n["id"] for n in res.graph["nodes"] if n["label"] == "Mantle Convection")
    c: dict[str, Any] = next(c for c in res.graph["concepts"] if c["node_id"] == nid)
    assert c["kernel_task"]["kind"] == "rubric" and res.items[nid]
    assert all(r.startswith("Explains that ") for r in c["kernel_task"]["rubric"])  # FR-KER-5


async def test_D_108_a_saved_map_never_asks_the_wrong_exercise() -> None:
    mcq = [{"prompt": "What moves?", "choices": ["Rock", "Air"], "correct": 0, "why": "Hot rock."}]
    good = concept("math", {"family": "prob.bayes"}, mcq)
    loop, store, _ = loop_with(good)
    user = uuid.uuid4()
    asked = open_id(await loop.start(user, good))
    assert store.items[asked].kind == "math"
    old = dataclasses.replace(good, label="Mantle Convection")
    store.concept_rows[old.id] = old
    view = await loop.start(user, old)  # its maths question was already open
    assert oracle_of(old) == view["oracle"] == "rubric"
    now = await store.open_item(user, old.id)
    assert now is not None and now.id != asked and now.kind == "rubric"
