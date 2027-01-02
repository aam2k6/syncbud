"""Plain Teach (FR-LOOP-3, D-130): a worked example in which the learner predicts two steps.

The kernel makes the example (`walk`) and checks each prediction (`check_step`). Only what the
learner may see goes into a message: steps up to the open prediction, never its answer, and for a
traced run only the events before it.
"""

from __future__ import annotations

from typing import Any

from .a2ui import builders
from .store.models import Lesson

READY_AT = 0.7
EXAMPLES = 2  # at most this many are offered one after the other
PLACEHOLDER = {
    "rational": "for example 3/7 or 0.429",
    "integer": "a whole number",
    "json": "a Python value, for example [1, 2] or 3",
}


def _asks(lesson: Lesson) -> list[int]:
    return [k for k, s in enumerate(lesson.payload["steps"]) if s["ask"]]


def predictions(lesson: Lesson) -> int:
    return len(_asks(lesson))


def open_step(lesson: Lesson) -> int | None:
    """Index of the step whose prediction is open, None when the example is finished."""
    asks = _asks(lesson)
    return asks[len(lesson.results)] if len(lesson.results) < len(asks) else None


def ask_id(step: int) -> str:
    """Component id of a prediction; it comes back with the answer and says which step is meant."""
    return f"ask{step}"


def expected(step: dict[str, Any]) -> str:
    return builders.plain(step.get("text") or step["value"], 280)


def readiness(lesson: Lesson) -> float:
    """Mean of prediction correctness and interaction depth (the share of steps the learner
    opened; "Show me" opens a step for them, so it does not count)."""
    steps, asks = lesson.payload["steps"], _asks(lesson)
    here = open_step(lesson)
    seen = len(steps) if here is None else here
    worked = seen - sum(bool(r["shown"]) for r in lesson.results)
    right = sum(bool(r["correct"]) for r in lesson.results) / len(asks)
    return round((right + max(worked, 0) / len(steps)) / 2, 4)


def summary(lesson: Lesson) -> dict[str, Any]:
    done = open_step(lesson) is None
    score = readiness(lesson)
    return {
        "lesson_id": str(lesson.id),
        "done": done,
        "readiness": score,
        "ready": done and score >= READY_AT,
        # the last result says whether the kernel can make one more
        "more": done and lesson.number < EXAMPLES and lesson.results[-1].get("more", True),
    }


def used(lessons: list[Lesson]) -> list[dict[str, Any]]:
    """Params of the examples, so that no question repeats their numbers or inputs."""
    return [x.payload["item"]["params"] for x in lessons]


def _trace(lesson: Lesson) -> dict[str, Any] | None:
    item, steps = lesson.payload["item"], lesson.payload["steps"]
    events = item["params"].get("trace")
    if lesson.kind != "code" or not events:
        return None
    here = open_step(lesson)
    shown = events if here is None else events[: steps[here]["upto"] + 1]
    asks, n = _asks(lesson), len(lesson.results)
    out = []
    for k, e in enumerate(shown):
        note = {"call": "call starts", "line": "this line runs next"}.get(e["event"], "call ends")
        # the last event shown may be the one the open question is about
        if e["event"] == "return" and (here is None or k < len(shown) - 1) and e["gives"] != "None":
            note = f"call gives back {e['gives']}"
        out.append({**e, "event": note})
    return {
        "title": "Traced run",
        "code": item["code"],
        "steps": out,
        # after an answer, go on from where the question stopped the run
        "start": min(steps[asks[n - 1]]["upto"] + 1, len(shown) - 1) if n else 0,
    }


def render(lesson: Lesson) -> list[dict[str, Any]]:
    item, steps = lesson.payload["item"], lesson.payload["steps"]
    here = open_step(lesson)
    visible = steps if here is None else steps[: here + 1]
    media: list[dict[str, Any]] = []
    lead = None
    trace = _trace(lesson)
    if trace is not None:
        lead = 0
        media.append(builders.trace_stepper("trace", trace))
    events: list[dict[str, Any]] = []
    answered = 0
    for k, s in enumerate(visible):
        child = None
        if s["ask"]:
            result = lesson.results[answered] if answered < len(lesson.results) else None
            answered += 1
            child = len(media)
            media.append(
                {
                    "id": ask_id(k),
                    "component": "PredictionCheck",
                    "item_id": str(lesson.id),
                    "question": builders.plain(s["ask"], 280),
                    "answer": {
                        "kind": s["answer_kind"],
                        "placeholder": PLACEHOLDER[s["answer_kind"]],
                    },
                    "feedback": None
                    if result is None
                    else {
                        "correct": bool(result["correct"]),
                        "message": builders.plain(s["why"], 280),
                        "expected": expected(s),
                    },
                    "shown": bool(result and result["shown"]),
                }
            )
        events.append({"text": builders.plain(s["say"], 280), "child": child})
    root = {
        "id": "root",
        "component": "Timeline",
        "title": "Worked example" if lesson.number == 1 else f"Worked example {lesson.number}",
        "intro": builders.plain(item["prompt"], 280),
        "media": [m["id"] for m in media],
        "lead": lead,
        "events": events,
        "more": len(steps) - len(visible),
    }
    return builders.surface(surface_id(lesson), [root, *media])


def surface_id(lesson: Lesson) -> str:
    """Another id after each answer, so the browser draws the new state from scratch."""
    return f"lesson_{lesson.id.hex}_{len(lesson.results)}"
