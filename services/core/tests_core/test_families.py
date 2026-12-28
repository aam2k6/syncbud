"""D-108: a math exercise is used only for a concept whose name says that is what it practises."""

from __future__ import annotations

import json
from typing import Any

import pytest
from syncbud_core.compiler.families import _FITS, family_fits
from syncbud_core.compiler.pipeline import compile_aim
from syncbud_core.testing import FakeLLM
from syncbud_schemas._schema_files import load_schema

from .test_compiler import deps


@pytest.mark.parametrize(
    ("family", "label"),
    [
        ("prob.bayes", "Bayes' Theorem Formula"),
        ("prob.expected_value", "Expected Value"),
        ("prob.independent_events", "Independent Events"),
        ("algebra.linear_equation", "Solving Linear Equations"),
        ("algebra.quadratic_roots", "Quadratic Formula"),
        ("calculus.derivative_at_point", "Derivative at a Point"),
        ("calculus.definite_integral", "Definite Integral"),
        ("stats.median", "Median"),
        ("linalg.determinant", "Determinant of a Matrix"),
        ("arith.fraction_ops", "Adding Fractions"),
    ],
)
def test_D_108_a_family_fits_its_own_topic(family: str, label: str) -> None:
    assert family_fits(family, label)


@pytest.mark.parametrize(
    ("family", "label"),
    [  # all but the last five were on real maps made by the local model
        ("algebra.linear_equation", "Mantle Convection"),
        ("algebra.linear_equation", "Why Use Linear Regression"),
        ("calculus.derivative_at_point", "Exponential Growth Pattern"),
        ("calculus.derivative_at_point", "Ordered List"),
        ("arith.fraction_ops", "Left Subarray"),
        ("prob.combinations", "Joint Probability"),
        ("stats.mean", "R-Squared Value"),
        ("algebra.quadratic_roots", "Root Node"),
        ("stats.mean", "Average-Case Time"),
        ("stats.mean", "Meaning of Interest"),
        ("calculus.derivative_at_point", "Financial Derivatives"),
        ("no.such_family", "Derivatives"),
    ],
)
def test_D_108_a_family_never_covers_another_idea(family: str, label: str) -> None:
    assert not family_fits(family, label)


def test_D_108_every_family_the_schema_allows_has_a_rule() -> None:
    text = json.dumps(load_schema("compiler/ConceptDetails.json"))
    item = json.loads(text)["properties"]["concepts"]["items"]["properties"]["math_family"]
    assert set(item["anyOf"][0]["enum"]) == set(_FITS)


async def test_D_108_a_misfit_gets_quiz_questions_in_the_map(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import syncbud_core.compiler.pipeline as p

    def never(family: str, label: str) -> bool:
        return False

    monkeypatch.setattr(p, "family_fits", never)
    res = await compile_aim(deps(FakeLLM()), "Understand Bayes' theorem")
    assert res.status == "ready" and res.graph is not None
    c4: dict[str, Any] = next(c for c in res.graph["concepts"] if c["node_id"] == "c4")
    assert c4["kernel_task"]["kind"] == "rubric" and res.items["c4"]
