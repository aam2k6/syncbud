"""A second look at the check questions of concepts without a kernel (D-101, D-104).

The model answers each question without seeing the marked answer, and may call several choices
right, or none. A question stays only when exactly the marked choice is called right. It judges
a concept's questions in one call; a question the reply leaves out was not checked and is dropped too.
"""

from __future__ import annotations

import random
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import structlog

from .. import prompts

log = structlog.get_logger()

BATCH = 7  # a concept's whole set in one call, so a failed call never hides a rejection

Ask = Callable[[list[dict[str, str]]], Awaitable[Any]]  # messages -> QuizReview


def review_messages(
    questions: Sequence[dict[str, Any]], seed: int = 100
) -> tuple[list[dict[str, str]], list[list[int]]]:
    """The prompt and, per question, the order its choices are shown in (never the key)."""
    orders, parts = [], []
    for j, q in enumerate(questions, 1):
        order = list(range(len(q["choices"])))
        random.Random(f"{seed}:{q['prompt']}").shuffle(order)  # layout only, not security
        orders.append(order)
        rows = "\n".join(f"{n}. {q['choices'][k]}" for n, k in enumerate(order, 1))
        parts.append(f"Question {j}: {q['prompt']}\n{rows}")
    return prompts.render("quiz_review", data={"questions": "\n\n".join(parts)}), orders


async def called_right(
    questions: Sequence[dict[str, Any]], ask: Ask, batch: int = BATCH, seed: int = 100
) -> list[set[int] | None]:
    """Per question the choices the model calls right; None when it gave no answer."""
    out: list[set[int] | None] = [None] * len(questions)
    for at in range(0, len(questions), batch):
        part = questions[at : at + batch]
        messages, orders = review_messages(part, seed)
        for a in (await ask(messages)).answers:
            j = a.question - 1
            if j < len(part) and out[at + j] is None:
                out[at + j] = {orders[j][n.root - 1] for n in a.correct if n.root <= len(orders[j])}
    return out


async def fair(
    questions: Sequence[dict[str, Any]], ask: Ask, batch: int = BATCH
) -> list[dict[str, Any]]:
    """The questions whose marked choice is the only one called right."""
    got = await called_right(questions, ask, batch)
    kept = [q for q, right in zip(questions, got, strict=True) if right == {q["correct"]}]
    if len(kept) < len(questions):
        log.info("compile.quiz_checked", asked=len(questions), kept=len(kept))
    return kept
