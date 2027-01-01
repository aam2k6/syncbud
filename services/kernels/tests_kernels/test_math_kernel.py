from __future__ import annotations

from fractions import Fraction

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from syncbud_kernels import math_kernel
from syncbud_kernels.answers import (
    AnswerError,
    parse_literal,
    parse_rational,
    rational_matches,
    show,
)
from syncbud_schemas.kernels.KernelItem import KernelItem

FAMILIES = sorted(math_kernel.FAMILIES)


def test_FR_KER_3_registry_matches_schema_enum() -> None:
    from syncbud_schemas.kernels.KernelTask import KernelTask1

    enum = KernelTask1.model_fields["family"].annotation
    assert set(FAMILIES) == set(enum.__args__)  # type: ignore[union-attr]


@pytest.mark.parametrize("family", FAMILIES)
@given(
    seed=st.integers(min_value=0, max_value=10_000), surface=st.integers(min_value=0, max_value=2)
)
@settings(max_examples=25, deadline=None)
def test_FR_KER_1_contract_generate_solve_check(family: str, seed: int, surface: int) -> None:
    item = math_kernel.generate(family, seed, surface).as_dict()
    KernelItem.model_validate(item)  # schema-valid, prompt <= 280, no URLs
    assert item == math_kernel.generate(family, seed, surface).as_dict()  # deterministic
    expected = math_kernel.solve(item)
    assert math_kernel.check(item, show(expected))["correct"]
    wrong = show(expected + 1)
    verdict = math_kernel.check(item, wrong)
    assert (
        not verdict["correct"] and verdict["expected"] == show(expected) and not verdict["judged"]
    )


def test_FR_KER_3_bayes_is_exact() -> None:
    item = {
        "family": "prob.bayes",
        "params": {"prior": "1/100", "sensitivity": "9/10", "false_positive": "1/10"},
    }
    assert math_kernel.solve(item) == Fraction(9, 108)


def test_FR_LOOP_8_surfaces_differ() -> None:
    prompts = {math_kernel.generate("prob.bayes", 1, s).prompt for s in range(3)}
    assert len(prompts) == 3


def test_FR_KER_3_unknown_family() -> None:
    with pytest.raises(math_kernel.UnknownFamilyError):
        math_kernel.generate("prob.magic", 0, 0)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("3/7", Fraction(3, 7)),
        ("-2", Fraction(-2)),
        (" 1 2/3 ", Fraction(5, 3)),
        ("50%", Fraction(1, 2)),
        ("0.25", Fraction(1, 4)),
    ],
)
def test_answers_parse_rational(text: str, value: Fraction) -> None:
    assert parse_rational(text)[0] == value


def test_answers_decimals_need_three_significant_digits() -> None:
    expected = Fraction(1, 12)  # 0.08333...
    assert rational_matches(expected, "0.0833")
    assert rational_matches(expected, "8.33%")
    assert not rational_matches(expected, "0.08")
    assert not rational_matches(expected, "0.0834")


@pytest.mark.parametrize("text", ["__import__('os').system('x')", "1/0", "abc", "", "x" * 600])
def test_answers_reject_without_evaluating(text: str) -> None:
    with pytest.raises(AnswerError):
        parse_rational(text)


def test_answers_literals_are_data_only() -> None:
    assert parse_literal("(1, 2)") == [1, 2]
    assert parse_literal("true") is True
    with pytest.raises(AnswerError):
        parse_literal("__import__('os').getcwd()")


def test_D_102_formulas_read_as_a_learner_writes_them() -> None:
    for name in math_kernel.FAMILIES:
        for seed in range(40):
            for surface in range(3):
                prompt = math_kernel.generate(name, seed, surface).prompt
                assert "*x" not in prompt and "**" not in prompt and "*t" not in prompt, prompt
    divisions = [
        i.prompt
        for i in (math_kernel.generate("arith.fraction_ops", s, 0) for s in range(80))
        if i.params["op"] == "/"
    ]
    assert divisions and all(p.count("/") == 1 or "(" in p for p in divisions)


def test_D_102_minus_zero_and_a_half() -> None:
    from fractions import Fraction

    from syncbud_kernels.answers import parse_rational

    assert parse_rational("-0 1/2")[0] == Fraction(-1, 2)
    assert parse_rational("-1 1/2")[0] == Fraction(-3, 2)


def test_D_102_one_equation_has_one_set_of_numbers() -> None:
    for seed in range(60):
        p = math_kernel.generate("algebra.quadratic_roots", seed, 0).params
        assert p["r1"] < p["r2"]


@pytest.mark.parametrize(
    ("text", "correct"),
    [("{n}", True), ("{n}.0", True), ("{n}.5", False), ("{n}/7", False), ("50%", False)],
)
def test_D_103_a_readable_number_is_marked_not_asked_again(text: str, correct: bool) -> None:
    item = next(
        i
        for name in math_kernel.FAMILIES
        for seed in range(5)
        if (i := math_kernel.generate(name, seed, 0).as_dict())["answer_kind"] == "integer"
    )
    n = int(math_kernel.solve(item))
    assert math_kernel.check(item, text.format(n=n))["correct"] is correct
    with pytest.raises(AnswerError, match="whole number"):
        math_kernel.check(item, "abc")
