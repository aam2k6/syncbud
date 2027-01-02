from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


def now() -> datetime:
    return datetime.now(UTC)


@dataclass(slots=True)
class Upload:
    id: uuid.UUID
    user_id: uuid.UUID
    filename: str
    kind: str  # pdf | txt | md
    size: int
    content: bytes
    sha256: str


@dataclass(slots=True)
class Aim:
    id: uuid.UUID
    user_id: uuid.UUID
    text: str
    upload_ids: list[str]
    status: str
    message: str | None = None
    aim_type: dict[str, float] | None = None
    graph_id: uuid.UUID | None = None
    created_at: datetime = field(default_factory=now)
    concept_count: int = 0


@dataclass(slots=True)
class Concept:
    id: uuid.UUID
    aim_id: uuid.UUID
    node_id: str
    position: int
    label: str
    summary: str
    oracle: str  # math | code | rubric
    kernel_task: dict[str, Any]
    relations: list[dict[str, Any]]  # {id, subject, relation, object, order, essential}
    prereqs: list[str]  # node ids
    mcq: list[dict[str, Any]] = field(default_factory=list)
    preparing: bool = False  # D-036: details are placeholders until the background fill


@dataclass(slots=True)
class ConceptState:
    stage: str = "NEW"  # NEW | TEACH | TRANSFER | UNDERSTOOD
    score: float = 0.0
    answered: int = 0
    correct: int = 0


@dataclass(slots=True)
class Item:
    id: uuid.UUID
    user_id: uuid.UUID
    concept_id: uuid.UUID
    kind: str
    seed: int
    surface: int
    payload: dict[str, Any]  # server-only: may hold the answer key (rubric)
    answered_at: datetime | None = None
    created_at: datetime = field(default_factory=now)


@dataclass(slots=True)
class Lesson:
    """A worked example with predictions (FR-LOOP-3, D-130). `results` has one entry per
    prediction answered so far: {correct, shown, at}."""

    id: uuid.UUID
    user_id: uuid.UUID
    concept_id: uuid.UUID
    number: int  # 1 for the first example of this concept
    kind: str  # math | code
    payload: dict[str, Any]  # server-only: holds the answers and the steps still to come
    results: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Evidence:
    concept_id: uuid.UUID
    outcome: float
    weight: float
    judged: bool
    created_at: datetime


def preparing_message(n: int, total: int) -> str | None:
    """The aim message while concepts are still being prepared (D-032, D-036)."""
    return f"{n} of {total} concepts are still being prepared." if n else None


GAVE_UP = "could not be prepared yet."


def gave_up_message(n: int, total: int) -> str:
    """The aim message once the background fill has used up its attempts (D-036)."""
    return f"{n} of {total} concepts {GAVE_UP}"


QUEUED_AGAIN = "queued again"  # the job stage that counts them (D-127)


def filled_fields(entry: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    """Concept row fields from a filled AimGraph concept entry (D-036)."""
    essential = set(entry["essential_relation_ids"])
    task = entry["kernel_task"] or {"kind": "rubric", "rubric": ["Explains the idea correctly"]}
    return {
        "oracle": task["kind"],
        "kernel_task": task,
        "relations": [{**r, "essential": r["id"] in essential} for r in entry["relations"]],
        "mcq": list(items),
    }


def concepts_from_graph(
    aim_id: uuid.UUID,
    graph: dict[str, Any],
    items: dict[str, list[dict[str, Any]]],
    preparing: frozenset[str] = frozenset(),
) -> list[Concept]:
    labels = {n["id"]: n for n in graph["nodes"]}
    prereqs: dict[str, list[str]] = {}
    for e in graph["edges"]:
        if e["type"] == "prereq":
            prereqs.setdefault(e["target"], []).append(e["source"])
    out = []
    for pos, c in enumerate(graph["concepts"]):
        node = labels[c["node_id"]]
        essential = set(c["essential_relation_ids"])
        task = c["kernel_task"] or {"kind": "rubric", "rubric": ["Explains the idea correctly"]}
        out.append(
            Concept(
                id=uuid.uuid4(),
                aim_id=aim_id,
                node_id=c["node_id"],
                position=pos,
                label=node["label"],
                summary=c.get("summary") or node.get("description") or "",
                oracle=task["kind"],
                kernel_task=task,
                relations=[{**r, "essential": r["id"] in essential} for r in c["relations"]],
                prereqs=sorted(prereqs.get(c["node_id"], [])),
                mcq=list(items.get(c["node_id"], [])),
                preparing=c["node_id"] in preparing,
            )
        )
    return out
