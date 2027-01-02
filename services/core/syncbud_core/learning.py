"""The plain learning loop (no hobby skin yet).

Start a concept -> a worked example with two predictions where a kernel can make one (stage
TEACH, teach.py) -> items from its oracle (math/code kernels, or rubric check questions)
-> each answer is checked by the kernel (never by an LLM where a kernel exists) and stored as
evidence (kernel weight 3.0, rubric 1.5, "judged, not proven") -> score = weighted mean of the
last 6 outcomes -> UNDERSTOOD at >= 0.8 once at least 4 items were answered. Predictions are kept
with the lesson and do not count towards UNDERSTOOD.
"""

from __future__ import annotations

import hashlib
import random
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import structlog

from . import teach
from .a2ui import builders
from .compiler.families import family_fits
from .compiler.items import catch_all, names_a_position, unlabelled
from .compiler.kernels import KernelCallError, KernelClient, KernelUnavailableError
from .store import Concept, ConceptState, Item, LearningStore, Lesson
from .store.models import now

log = structlog.get_logger()

ROUND = 4
WINDOW = 6
FRESH_TRIES = 6  # small number ranges give the same maths question twice now and then
UNDERSTOOD_AT = 0.8
WEIGHT_KERNEL = 3.0
WEIGHT_RUBRIC = 1.5
PLACEHOLDER = {
    "rational": "for example 3/7 or 0.429",
    "integer": "a whole number",
    "json": "a Python value, for example [1, 2] or 3",
}


TEACH_ACTIONS = ("predict", "show_me", "let_me_try", "another_example", "open_example")


class LoopError(LookupError):
    """Unknown or foreign concept/item (maps to 404)."""


def node_states(
    concepts: Sequence[Concept], states: dict[uuid.UUID, ConceptState]
) -> dict[str, str]:
    understood = {
        c.node_id for c in concepts if (s := states.get(c.id)) and s.stage == "UNDERSTOOD"
    }
    out = {}
    for c in concepts:
        s = states.get(c.id)
        if c.preparing:  # D-036: details still being filled in the background
            out[c.node_id] = "preparing"
        elif s is not None and s.stage == "UNDERSTOOD":
            out[c.node_id] = "understood"
        elif s is not None and s.stage in ("TEACH", "TRANSFER"):
            out[c.node_id] = "in_progress"
        elif all(p in understood for p in c.prereqs):
            out[c.node_id] = "available"
        else:
            out[c.node_id] = "locked"
    return out


def start_concept(
    concepts: Sequence[Concept], states: dict[uuid.UUID, ConceptState]
) -> Concept | None:
    """FR-AIM-7 default: the first concept whose prerequisites are understood."""
    ns = node_states(concepts, states)
    for want in ("in_progress", "available"):
        for c in concepts:
            if ns[c.node_id] == want:
                return c
    return next(
        (c for c in concepts if ns[c.node_id] not in ("understood", "preparing")),
        next((c for c in concepts if not c.preparing), None),
    )


def _seed(user_id: uuid.UUID, concept_id: uuid.UUID, n: int) -> int:
    return (
        int(hashlib.sha256(f"{user_id}:{concept_id}:{n}".encode()).hexdigest()[:8], 16)
        % 2_000_000_000
    )


def _statement(r: dict[str, Any]) -> str:
    return f"{r['subject']} {r['relation']} {r['object']}"[:120]


def _fallback_mcq(concept: Concept, others: Sequence[Concept], n: int) -> dict[str, Any] | None:
    """A check question built only from the graph: which statement belongs to this concept?"""

    mine = [_statement(r) for r in concept.relations if r.get("essential")] or [
        _statement(r) for r in concept.relations
    ]
    pool = [
        _statement(r)
        for o in others
        if o.id != concept.id
        for r in o.relations
        if r.get("essential")
    ]
    pool = [p for p in dict.fromkeys(pool) if p not in mine]
    if not mine or len(pool) < 2:
        return None
    right = mine[n % len(mine)]
    wrong = [pool[(n + k) % len(pool)] for k in range(min(3, len(pool)))]
    choices = list(dict.fromkeys([*wrong, right]))
    pos = n % len(choices)
    choices.remove(right)
    choices.insert(pos, right)
    return {
        "prompt": f"Which statement is a key idea of {concept.label}?",
        "choices": choices,
        "correct": pos,
        "why": f"It is one of the essential relations of {concept.label}.",
        "asks_for": right,  # hidden from "Key ideas" while this question is open
    }


def oracle_of(concept: Concept) -> str:
    """How this concept is checked. Maps made before D-108 may hold a maths exercise that is not
    about the concept: those are asked as a quiz."""
    if concept.oracle == "math" and not family_fits(
        str(concept.kernel_task.get("family")), concept.label
    ):
        return "rubric"
    return concept.oracle


def usable(mcq: dict[str, Any]) -> bool:
    """A stored question that can be shown and checked (a bad one must not lock the concept)."""
    choices, right = mcq.get("choices"), mcq.get("correct")
    return (
        isinstance(choices, list)
        and len(choices) > 1
        and type(right) is int
        and 0 <= right < len(choices)
    )


def shuffled(mcq: dict[str, Any], seed: int) -> dict[str, Any]:
    """D-100: the options in an order fixed by the item's seed. Models put the right choice first
    or second about 4 times in 5, so their own order gives answers away. A catch-all choice
    ("all of the above") in an older map stays last, and a question that points at positions
    ("the second choice") keeps its order."""
    if names_a_position(mcq["prompt"], mcq["choices"], mcq.get("why") or ""):
        return mcq
    choices = unlabelled(mcq["choices"])
    order = [k for k in range(len(choices)) if not catch_all(choices[k])]
    random.Random(seed).shuffle(order)  # layout only, not security
    order += [k for k in range(len(choices)) if catch_all(choices[k])]
    return {
        **mcq,
        "choices": [choices[k] for k in order],
        "correct": order.index(mcq["correct"]),
    }


NO_QUESTION = "No check question is available for this concept yet."
NEXT_LATER = "The next question is not ready yet. Open this page again in a moment."


def _no_question(surface_id: str, message: str = NO_QUESTION) -> list[dict[str, Any]]:
    return builders.surface(
        surface_id,
        [
            {
                "id": "root",
                "component": "FallbackCard",
                "message": message,
            }
        ],
    )


@dataclass
class Loop:
    store: LearningStore
    kernels: KernelClient

    async def _math(
        self, user_id: uuid.UUID, concept: Concept, n: int, surface: int
    ) -> tuple[int, dict[str, Any]]:
        """A maths question with numbers this learner has not had here (its answer was shown)."""
        lessons = await self.store.lessons(user_id, concept.id)
        asked = [*teach.used(lessons), *await self.store.asked_params(user_id, concept.id)]
        if lessons:  # FR-LOOP-8: not the wording of the example
            surface = (surface + lessons[0].payload["item"]["surface"] + 1) % 3
        for k in range(FRESH_TRIES):
            seed = _seed(user_id, concept.id, n + 10_000 * k)
            payload = await self.kernels.run(
                "math",
                "generate",
                {"family": concept.kernel_task["family"], "seed": seed, "surface": surface},
            )
            if payload.get("params") not in asked:
                break
        return seed, payload

    async def _new_item(self, user_id: uuid.UUID, concept: Concept, tries: int = 3) -> Item | None:
        """The next question, or None when there is none. D-102: nothing is stored then, and
        a kernel that is down raises instead, so the learner can simply try again."""
        n = await self.store.count_items(user_id, concept.id)
        seed, surface = _seed(user_id, concept.id, n), n % 3
        task = concept.kernel_task
        payload: dict[str, Any] | None = None
        kind = oracle_of(concept)
        try:
            if kind == "math":
                seed, payload = await self._math(user_id, concept, n, surface)
            elif kind == "code":
                # no input comes back, with its answer already shown, before all were used
                asked = await self.store.asked_params(user_id, concept.id)
                shown = teach.used(await self.store.lessons(user_id, concept.id))
                payload = await self.kernels.run(
                    "code",
                    "generate",
                    {
                        "spec": task["spec"],
                        "seed": seed,
                        "surface": surface,
                        "asked": [
                            *[args for p in shown for args in p["shows"]],
                            *[p["args"] for p in asked if "args" in p],
                        ],
                    },
                )
        except KernelUnavailableError:
            raise
        except (KernelCallError, OSError) as exc:
            log.warning(
                "loop.kernel_generate_failed", concept=str(concept.id), error=str(exc)[:200]
            )
            payload = None
        if payload is None:
            kind = "rubric"
            good = [q for q in concept.mcq if usable(q)]
            mcq = good[n % len(good)] if good else None
            if mcq is None:
                others = await self.store.concepts(concept.aim_id)
                mcq = _fallback_mcq(concept, others, n)
            if mcq is None:
                return None
            payload = {"mcq": shuffled(mcq, seed)}
        surface = int(payload.get("surface", surface))
        item = Item(uuid.uuid4(), user_id, concept.id, kind, seed, surface, payload)
        if await self.store.add_item(item, had=n):
            return item
        # D-105: a second tap or tab was faster. Show the question it made; if that one is
        # answered already, make the next one from the new count
        faster = await self.store.open_item(user_id, concept.id)
        if faster is None and tries > 1:
            return await self._new_item(user_id, concept, tries - 1)
        return faster

    def _render(
        self, item: Item, n: int, feedback: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        sid = f"item_{item.id.hex}"
        title = f"Question {n}"
        p = item.payload
        if item.kind == "rubric":
            mcq = p["mcq"]
            options = [
                {"id": f"o{k}", "label": builders.plain(c, 120) or "-"}
                for k, c in enumerate(mcq["choices"])
            ]
            return builders.scenario(
                sid,
                str(item.id),
                title,
                mcq["prompt"],
                {"kind": "choice", "options": options},
                judged=True,
                feedback=feedback,
            )
        kind = p["answer_kind"]
        answer = {
            "kind": kind if kind in PLACEHOLDER else "text",
            "placeholder": PLACEHOLDER.get(kind, "your answer"),
        }
        trace = None
        params = p.get("params") or {}
        if item.kind == "code" and params.get("trace"):
            trace = {"title": "Traced run", "code": p.get("code") or "", "steps": params["trace"]}
        return builders.scenario(
            sid,
            str(item.id),
            title,
            p["prompt"],
            answer,
            judged=False,
            tex=p.get("tex"),
            code=p.get("code"),
            trace=trace,
            feedback=feedback,
        )

    async def view(
        self, user_id: uuid.UUID, concept: Concept, extra: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        state = (await self.store.states(user_id, [concept.id])).get(concept.id) or ConceptState()
        a2ui = list(extra or [])
        surface_id = f"concept_{concept.id.hex}"
        asked = None
        kind = oracle_of(concept)  # an older map may hold an example about something else (D-108)
        lessons = [x for x in await self.store.lessons(user_id, concept.id) if x.kind == kind]
        if state.stage == "TEACH" and lessons:
            a2ui += teach.render(lessons[-1])
            surface_id = teach.surface_id(lessons[-1])
        elif state.stage != "UNDERSTOOD":
            item = await self.store.open_item(user_id, concept.id)
            if item is not None and item.kind == "rubric" and not item.payload.get("mcq"):
                await self.store.answer_item(item.id)  # stored empty before D-102: close it
                item = None
            if item is not None and item.kind == "math" and oracle_of(concept) != "math":
                await self.store.answer_item(item.id)  # D-108: an exercise about something else
                item = None
            message = NO_QUESTION
            try:
                item = item or await self._new_item(user_id, concept)
            except (KernelUnavailableError, OSError):
                if extra is None:
                    raise
                message = NEXT_LATER  # the answer just given is saved: show its result (D-102)
            if item is None:
                a2ui += _no_question(surface_id, message)
            else:
                a2ui += self._render(item, await self.store.count_items(user_id, concept.id))
                surface_id = f"item_{item.id.hex}"
                asked = (item.payload.get("mcq") or {}).get("asks_for")
        return {
            "concept_id": str(concept.id),
            "aim_id": str(concept.aim_id),
            "label": builders.plain(concept.label, 120) or "Concept",
            "summary": builders.plain(concept.summary, 280),
            "oracle": oracle_of(concept),
            "relations": [
                builders.plain(f"{r['subject']} {r['relation']} {r['object']}", 280)
                for r in sorted(concept.relations, key=lambda r: r["order"])
                if r.get("essential") and _statement(r) != asked
            ][:6],
            "stage": state.stage,
            "progress": {"answered": state.answered, "correct": state.correct, "total": ROUND},
            "score": round(min(max(state.score, 0.0), 1.0), 4),
            "teach": teach.summary(lessons[-1]) if lessons else None,
            "surface_id": surface_id,
            "a2ui": a2ui,
        }

    async def _move(
        self, user_id: uuid.UUID, concept: Concept, before: Sequence[str], to: str
    ) -> None:
        """Change the stage and log it (FR-LOOP-1); nothing happens from any other stage."""
        if await self.store.move_stage(user_id, concept.id, before, to):
            log.info("loop.stage", concept=str(concept.id), before="|".join(before), to=to)

    async def _example(
        self, user_id: uuid.UUID, concept: Concept, number: int
    ) -> dict[str, Any] | None:
        """Example `number`, not saved. None when there is none for this concept: no kernel, or no
        good place to ask. A kernel that is down raises."""
        kind, task = oracle_of(concept), concept.kernel_task
        if kind not in ("math", "code"):
            return None
        seed = _seed(user_id, concept.id, -number)
        before = teach.used(await self.store.lessons(user_id, concept.id))
        asked = await self.store.asked_params(user_id, concept.id)
        payload: dict[str, Any]
        if kind == "math":
            payload = {"family": task["family"], "seed": seed, "asked": [*before, *asked]}
        else:
            questions = [p["args"] for p in asked if "args" in p]
            shown = [a for p in before if "args" in p for a in [p["args"], *p["shows"]]]
            payload = {
                "spec": task["spec"],
                "seed": seed,
                "asked": [*shown, *questions],
                "questions": questions,
            }
        try:
            return await self.kernels.run(kind, "walk", payload)
        except KernelUnavailableError:
            raise
        except KernelCallError as exc:
            log.info("loop.no_example", concept=str(concept.id), reason=str(exc)[:200])
            return None

    async def _new_lesson(self, user_id: uuid.UUID, concept: Concept, number: int) -> bool:
        made = await self._example(user_id, concept, number)
        if made is None:
            return False
        lesson = Lesson(uuid.uuid4(), user_id, concept.id, number, oracle_of(concept), made)
        await self.store.add_lesson(lesson)  # False: a second tab was faster, its example counts
        return True

    async def _has_more(self, user_id: uuid.UUID, concept: Concept, number: int) -> bool:
        """Whether "Another example" can be offered. Unknown counts as yes: it is tried again."""
        if number > teach.EXAMPLES:
            return False
        try:
            return await self._example(user_id, concept, number) is not None
        except (KernelUnavailableError, OSError):
            return True

    async def start(self, user_id: uuid.UUID, concept: Concept) -> dict[str, Any]:
        state = (await self.store.states(user_id, [concept.id])).get(concept.id)
        if state is None or state.stage == "NEW":
            has = await self._new_lesson(user_id, concept, 1)
            # to TRANSFER only until BUILD exists (M4)
            await self._move(user_id, concept, ["NEW"], "TEACH" if has else "TRANSFER")
        return await self.view(user_id, concept)

    async def _teach_act(
        self, user_id: uuid.UUID, lesson_id: uuid.UUID, name: str, answer: str, component: str
    ) -> dict[str, Any]:
        lesson = await self.store.get_lesson(lesson_id)
        if lesson is None or lesson.user_id != user_id:
            raise LoopError("lesson")
        concept = await self.store.get_concept(lesson.concept_id)
        if concept is None:
            raise LoopError("concept")
        verdict = None
        here, answered = teach.open_step(lesson), len(lesson.results)
        if name == "let_me_try":
            await self._move(user_id, concept, ["TEACH"], "TRANSFER")
        elif name == "open_example":
            await self._move(user_id, concept, ["TRANSFER"], "TEACH")
        elif name == "another_example":
            # not before this one is finished, and never more than are offered
            # none left after all: the learner stays at this example, and the page says so
            if teach.summary(lesson)["more"]:
                await self._new_lesson(user_id, concept, lesson.number + 1)
        elif here is not None and component == teach.ask_id(here):
            # an answer from an older page, or sent twice, never counts for the next step
            step = lesson.payload["steps"][here]
            shown = name == "show_me"
            right = False
            if not shown:  # checked first: a kernel that is down takes no prediction (D-102)
                out = await self.kernels.run(
                    lesson.kind, "check_step", {"step": step, "answer": answer}
                )
                right = bool(out["correct"])
            result = {"correct": right, "shown": shown, "at": now().isoformat()}
            if answered + 1 == teach.predictions(lesson):
                result["more"] = await self._has_more(user_id, concept, lesson.number + 1)
            if await self.store.add_result(lesson.id, answered, result):
                verdict = {
                    "correct": right,
                    "score": 1.0 if right else 0.0,
                    "explanation": builders.plain(step["why"], 280),
                    "expected": teach.expected(step),
                    "judged": False,
                }
        return {"verdict": verdict, "concept": await self.view(user_id, concept)}

    async def act(
        self, user_id: uuid.UUID, item_id: uuid.UUID, name: str, answer: str, component: str = ""
    ) -> dict[str, Any]:
        if name in TEACH_ACTIONS:
            return await self._teach_act(user_id, item_id, name, answer, component)
        item = await self.store.get_item(item_id)
        if item is None or item.user_id != user_id:
            raise LoopError("item")
        concept = await self.store.get_concept(item.concept_id)
        if concept is None:
            raise LoopError("concept")
        n = await self.store.count_items(user_id, concept.id)
        if item.kind == "rubric" and not item.payload.get("mcq"):
            raise LoopError("item")  # an empty item from before D-102 has nothing to answer
        if item.answered_at is None and item.kind == "math" and oracle_of(concept) != "math":
            await self.store.answer_item(item.id)  # D-108: sent from a page opened before
            return {
                "verdict": {
                    "correct": False,
                    "score": 0.0,
                    "explanation": "This question was replaced by a better one. It did not count.",
                    "expected": "",
                    "judged": True,
                },
                "concept": await self.view(user_id, concept, extra=[]),
            }
        # D-102: check first, so a kernel that is down never uses up the learner's answer
        checked = None
        if name != "skip" and item.answered_at is None:
            checked = await self._check(item, answer)
        if not await self.store.answer_item(item.id):  # double submit: show the current state
            return {
                "verdict": {
                    "correct": False,
                    "score": 0.0,
                    "explanation": "This question was already answered.",
                    "expected": "",
                    "judged": item.kind == "rubric",
                },
                "concept": await self.view(user_id, concept, extra=[]),
            }
        if checked is None:
            verdict = {
                "correct": False,
                "score": 0.0,
                "explanation": "Skipped.",
                "expected": "",
                "judged": item.kind == "rubric",
            }
        else:
            verdict = checked
            weight = WEIGHT_RUBRIC if verdict["judged"] else WEIGHT_KERNEL
            await self.store.add_evidence(
                user_id,
                concept.id,
                item.id,
                "transfer",
                1.0 if verdict["correct"] else 0.0,
                weight,
                bool(verdict["judged"]),
            )
            await self._update_state(user_id, concept, bool(verdict["correct"]))
        feedback = {
            "correct": bool(verdict["correct"]),
            "message": verdict["explanation"],
            "expected": verdict["expected"] or "",
        }
        answered_card = self._render(item, n, feedback=feedback)
        return {
            "verdict": verdict,
            "concept": await self.view(user_id, concept, extra=answered_card),
        }

    async def _check(self, item: Item, answer: str) -> dict[str, Any]:
        if item.kind == "rubric":
            mcq = item.payload["mcq"]
            right = f"o{mcq['correct']}"
            ok = answer.strip() == right
            msg = "Correct." if ok else "Not quite."
            if mcq.get("why"):
                msg = f"{msg} {mcq['why']}"
            return {
                "correct": ok,
                "score": 1.0 if ok else 0.0,
                "explanation": builders.plain(msg, 280),
                "expected": builders.plain(mcq["choices"][mcq["correct"]], 280),
                "judged": True,
            }
        verdict = await self.kernels.run(
            item.kind, "check", {"item": item.payload, "answer": answer}
        )
        return verdict

    async def _update_state(self, user_id: uuid.UUID, concept: Concept, correct: bool) -> None:
        state = (await self.store.states(user_id, [concept.id])).get(concept.id) or ConceptState(
            "TRANSFER"
        )
        recent = await self.store.evidence(user_id, concept.id, WINDOW)
        if oracle_of(concept) == "rubric":  # D-108: not what an unrelated maths exercise gave
            recent = [e for e in recent if e.judged]
        total_w = sum(e.weight for e in recent)
        score = sum(e.outcome * e.weight for e in recent) / total_w if total_w else 0.0
        answered, n_correct = state.answered + 1, state.correct + (1 if correct else 0)
        if oracle_of(concept) != concept.oracle:  # D-108: answers to the wrong exercise
            answered, n_correct = len(recent), sum(e.outcome > 0 for e in recent)
        stage = "UNDERSTOOD" if answered >= ROUND and score >= UNDERSTOOD_AT else "TRANSFER"
        if state.stage == "UNDERSTOOD":
            stage = "UNDERSTOOD"  # M1 has no forgetting model yet (RETAINED arrives with spacing)
        if stage != state.stage:
            log.info("loop.stage", concept=str(concept.id), before=state.stage, to=stage)
        await self.store.put_state(
            user_id, concept.id, ConceptState(stage, round(score, 4), answered, n_correct)
        )
