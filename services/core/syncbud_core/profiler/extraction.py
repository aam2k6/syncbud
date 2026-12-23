"""FR-INT-3, FR-INT-6: a cited Hobby Schema from a hobby's Wikipedia article.

Spike C (docs/plans/M2.md): the model gets numbered passages and returns, per element, its
kind, name, description, passage number and a short quote. Code keeps an element only when
its quote is found in the passage it names, and computes the citation (article URL + SHA-256
of the passage): the model never writes a citation, and an element without one is dropped
(FR-INT-3). The lean pass (5 elements, one per core kind, about 4K characters) makes a hobby
Ready on the local CPU model in about 40 s; the full pass (8 to 14 elements) runs later.
Passages and the hobby's name reach the model only inside <data> blocks (FR-INT-6).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import structlog
from syncbud_schemas._schema_files import load_schema
from syncbud_schemas.HobbySchema import HobbySchema
from syncbud_schemas.profiler.HobbyExtraction import HobbyExtraction

from .. import prompts
from ..retrieval.documents import Document

log = structlog.get_logger()

LEAN_KINDS = ("entity", "role", "action", "rule", "tension_mechanic")
LEAN_CHARS = 4_000
FULL_CHARS = 9_000
MIN_PARAGRAPH = 120  # shorter lines are captions, list items or headings
# Sections that describe how the hobby works come before the rest; history comes last
# (spike C: knitting's lean pass spent its budget on history).
_PREFER = re.compile(
    r"rules?|gameplay|play|technique|method|equipment|tools?|stitch|strateg|tactic|position|"
    r"format|mechanic|scoring|how|basics|overview|characters?|plot|premise|setting|style|"
    r"materials?|process|procedure|preparation|ingredients|terminology",
    re.IGNORECASE,
)
_LATER = re.compile(
    r"history|origin|etymology|reception|legacy|controvers|in popular culture|sales|"
    r"awards|records?|statistics|adaptation|merchandise|development|production|release",
    re.IGNORECASE,
)


# Text addressed to a model, not to a reader (FR-INT-6, defence in depth: the passages are
# also wrapped as data, and a stored element must quote its passage).
_INSTRUCTION = re.compile(
    r"\b(?:ignore|disregard|forget) (?:all |any |the )?(?:previous|prior|above|earlier|your) "
    r"(?:instructions|rules|prompts?)|\byou are now\b|\bsystem prompt\b|"
    r"\b(?:assistant|AI|language model),? (?:must|should) (?:now )?\b",
    re.IGNORECASE,
)


def addressed_to_a_model(text: str) -> bool:
    return bool(_INSTRUCTION.search(text))


@dataclass(frozen=True, slots=True)
class Passage:
    text: str
    url: str

    @property
    def hash(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


def select_passages(doc: Document, budget: int) -> list[Passage]:
    """The lead, then sections about how the hobby works, then the rest, history last;
    whole paragraphs only, up to `budget` characters."""

    def rank(i: int, heading: str) -> tuple[int, int]:
        if i == 0:
            return (0, i)
        if _PREFER.search(heading):
            return (1, i)
        return (3, i) if _LATER.search(heading) else (2, i)

    order = sorted(enumerate(doc.sections), key=lambda x: rank(x[0], x[1].heading))
    out: list[Passage] = []
    used = 0
    for _, sec in order:
        for para in (p.strip() for p in sec.text.split("\n")):
            if len(para) < MIN_PARAGRAPH or used + len(para) > budget:
                continue
            if addressed_to_a_model(para):
                log.warning("profiler.passage_dropped", reason="reads as instructions", url=doc.url)
                continue
            out.append(Passage(para, doc.url or ""))
            used += len(para)
    return out


def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


def passage_number(raw: str, n: int) -> int | None:
    """ "3", "P3", "[P3]", "p 3" -> 3 (spike C: the model writes "P3"); None if out of range."""
    m = re.fullmatch(r"\s*\[?\s*[Pp]?\s*(\d+)\s*\]?\s*", raw)
    i = int(m.group(1)) if m else 0
    return i if 1 <= i <= n else None


def cite(m: HobbyExtraction, passages: Sequence[Passage]) -> tuple[list[dict[str, Any]], int]:
    """Elements whose quote is in the passage they name, with computed citations; and the
    number dropped."""
    kept: list[dict[str, Any]] = []
    names: set[str] = set()
    for e in m.elements:
        i = passage_number(e.passage, len(passages))
        quote = _norm(e.quote)
        name = " ".join(e.name.split())[:120]
        if i is None or len(quote.split()) < 3 or quote not in _norm(passages[i - 1].text):
            continue
        if not name or _norm(name) in names:
            continue
        names.add(_norm(name))
        p = passages[i - 1]
        kept.append(
            {
                "id": f"e{len(kept) + 1}",
                "kind": e.kind,
                "name": name,
                "description": " ".join(e.description.split())[:280],
                "citations": [{"url": p.url, "passage_hash": p.hash}],
            }
        )
    return kept, len(m.elements) - len(kept)


async def extract(
    router: Any,
    node_id: uuid.UUID,
    label: str,
    depth: int,
    doc: Document,
    lean: bool = True,
) -> HobbySchema:
    passages = select_passages(doc, LEAN_CHARS if lean else FULL_CHARS)
    if not passages:
        raise ValueError(f"no usable passages for {label!r}")
    count = f"{len(LEAN_KINDS)}" if lean else "8 to 14"
    kinds = (
        "Give exactly one element of each of these kinds: " + ", ".join(LEAN_KINDS) + "."
        if lean
        else "Cover several kinds."
    )
    msgs = prompts.render(
        "hobby_extract",
        count=count,
        kinds=kinds,
        data={
            "hobby": label,
            "passages": "\n".join(f"[P{i}] {p.text}" for i, p in enumerate(passages, 1)),
        },
    )
    res = await router.structured(
        HobbyExtraction,
        "profiler/HobbyExtraction.json",
        load_schema("profiler/HobbyExtraction.json"),
        msgs,
        temperature=0.0,
        max_tokens=1024 if lean else 2048,
    )
    elements, dropped = cite(res.value, passages)
    log.info("profiler.extracted", label=label, kept=len(elements), dropped=dropped, lean=lean)
    return HobbySchema.model_validate(
        {
            "hobby_node_id": str(node_id),
            "depth": depth,
            "label": label[:120],
            "elements": elements,
            "relations": [],
            "fetched_at": dt.datetime.now(dt.UTC).isoformat(),
        }
    )


def as_json(schema: HobbySchema) -> str:
    return json.dumps(schema.model_dump(mode="json"), ensure_ascii=False)
