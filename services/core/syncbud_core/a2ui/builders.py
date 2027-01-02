"""Server-side A2UI v1.0 builders for the learning catalog (FR-UI-1, FR-UI-6).

Every string goes through `plain()`: whitespace collapsed, anything URL-like (`://`) broken,
cut to the schema limit. Every message is validated before it leaves (validate_message).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from . import CATALOG_ID, PROTOCOL_VERSION, validate_message

_ID = re.compile(r"[^A-Za-z0-9_-]")


def plain(s: Any, limit: int) -> str:
    text = " ".join(str(s).split()).replace("://", ": //")
    return text[:limit]


def code_text(s: str, limit: int = 4000) -> str:
    """Code keeps its layout; only `://` is broken (FR-UI-6 no-URL rule)."""
    return s.replace("://", ": //")[:limit]


def safe_id(s: str, prefix: str = "s") -> str:
    out = _ID.sub("_", s)[:63]
    return out if out[:1].isalpha() or out[:1] == "_" else f"{prefix}{out}"[:64]


def surface(surface_id: str, components: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    msgs = [
        {
            "version": PROTOCOL_VERSION,
            "createSurface": {"surfaceId": surface_id, "catalogId": CATALOG_ID},
        },
        {
            "version": PROTOCOL_VERSION,
            "updateComponents": {"surfaceId": surface_id, "components": list(components)},
        },
    ]
    return [validate_message(m) for m in msgs]


def concept_graph(
    surface_id: str,
    title: str,
    nodes: Sequence[tuple[str, str, str]],  # (id, label, state)
    edges: Sequence[tuple[str, str]],
    selected: str | None,
) -> list[dict[str, Any]]:
    return surface(
        surface_id,
        [
            {
                "id": "root",
                "component": "ConceptGraph",
                "title": plain(title, 120),
                "nodes": [
                    {
                        "id": safe_id(i, "n"),
                        "label": plain(label, 120) or "Concept",
                        "kind": "Concept",
                        # the A2UI graph calls a concept still being prepared "pending"
                        "state": "pending" if state == "preparing" else state,
                    }
                    for i, label, state in nodes[:60]
                ],
                "edges": [
                    {"source": safe_id(a, "n"), "target": safe_id(b, "n"), "kind": "prereq"}
                    for a, b in edges[:150]
                ],
                "selected": safe_id(selected, "n") if selected else None,
            }
        ],
    )


def trace_stepper(id_: str, trace: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": id_,
        "component": "TraceStepper",
        "title": plain(trace.get("title", "Traced run"), 120),
        "code": code_text(trace["code"]),
        "steps": [
            {
                "line": max(int(s.get("line", 0)), 0),
                "note": plain(s.get("event", ""), 280),
                "vars": [
                    {"name": plain(v["name"], 40) or "_", "value": plain(v["value"], 120)}
                    for v in s.get("vars", [])[:12]
                ],
            }
            for s in trace["steps"][:200]
        ],
    }
    if trace.get("start"):
        out["start"] = int(trace["start"])
    return out


def scenario(
    surface_id: str,
    item_id: str,
    title: str,
    prompt: str,
    answer: dict[str, Any],
    *,
    judged: bool,
    tex: str | None = None,
    code: str | None = None,
    trace: dict[str, Any] | None = None,
    feedback: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    components: list[dict[str, Any]] = []
    media: list[str] = []
    if tex and len(tex) <= 280 and "://" not in tex:  # MathBlock limits; never cut a formula
        components.append({"id": "math", "component": "MathBlock", "tex": tex})
        media.append("math")
    if code:
        components.append(
            {"id": "code", "component": "CodeBlock", "code": code_text(code), "language": "python"}
        )
        media.append("code")
    if trace and trace.get("steps"):
        components.append(trace_stepper("trace", trace))
        media.append("trace")
    card: dict[str, Any] = {
        "id": "root",
        "component": "ScenarioCard",
        "item_id": item_id[:64],
        "title": plain(title, 120),
        "prompt": plain(prompt, 280) or "Answer the question.",
        "media": media,
        "answer": answer,
        "judged": judged,
        "feedback": (
            {
                "correct": bool(feedback["correct"]),
                "message": plain(feedback["message"], 280),
                "expected": plain(feedback["expected"], 280),
            }
            if feedback is not None
            else None
        ),
    }
    return surface(surface_id, [card, *components])
