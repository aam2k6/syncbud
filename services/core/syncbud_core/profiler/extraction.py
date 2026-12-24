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
# The full pass must leave room for its reply in the local 4096-token context: at 9,000
# characters it had 320 output tokens and every reply was cut off (D-074).
FULL_CHARS = 5_000
FULL_TOKENS = 1_536
# The full pass is background work: ~130 s alone on the CPU model, more beside a compile.
FULL_TIMEOUT_S = 420.0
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


# D-069, people and groups: only sections about their public work are read, never the lead
# (birth, family) or personal sections...
_WORK = re.compile(
    r"career|discograph|music|songs?|singles?|albums?|tours?|concerts?|performances?|"
    r"artistry|style|songwriting|recordings?|filmograph|works?|bibliograph|roles?|acting|"
    r"live|shows?|videograph|achievements|awards|legacy|influence",
    re.IGNORECASE,
)
_YEARS = re.compile(r"^\s*\d{4}")  # "2014-2018: 1989 and Reputation": career chronology
_PERSONAL_SECTION = re.compile(
    r"personal|early life|childhood|family|relationship|marri|child|private|health|death|"
    r"disappear|legal|religio|politic|philanthrop|wealth|controvers",
    re.IGNORECASE,
)
# ...and no element may be about their personal life: checked in code on every element.
_PERSONAL = re.compile(
    r"\b(?:married|marriage|marry|divorc\w*|wife|husband|spouse|partner|girlfriend|boyfriend|"
    r"dating|dated|romance|romantic|relationships?|engaged|fianc\w*|pregnan\w*|children|"
    r"sons?|daughters?|parents?|mother|father|sisters?|brothers?|family|born|birth|died|"
    r"death|funeral|illness|disease|diagnos\w*|addiction|rehab|arrest\w*|lawsuits?|sued|"
    r"religio\w*|faith|politic\w*|net worth|wealth|sexual\w*|private life|personal life|"
    r"lives in|grew up|childhood)\b",
    re.IGNORECASE,
)


def personal(text: str) -> bool:
    return bool(_PERSONAL.search(text))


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


def select_passages(doc: Document, budget: int, person: bool = False) -> list[Passage]:
    """The lead, then sections about how the hobby works, then the rest, history last;
    whole paragraphs only, up to `budget` characters. For a person or group (D-069): only
    work sections, never the lead or personal sections."""

    def allowed(i: int, heading: str) -> bool:
        if not person:
            return True
        work = _WORK.search(heading) or _YEARS.search(heading)
        return i > 0 and bool(work) and not _PERSONAL_SECTION.search(heading)

    def rank(i: int, heading: str) -> tuple[int, int]:
        if i == 0:
            return (0, i)
        if _PREFER.search(heading):
            return (1, i)
        return (3, i) if _LATER.search(heading) else (2, i)

    order = sorted(enumerate(doc.sections), key=lambda x: rank(x[0], x[1].heading))
    out: list[Passage] = []
    used = 0
    for i, sec in order:
        if not allowed(i, sec.heading):
            continue
        for para in (p.strip() for p in sec.text.split("\n")):
            if len(para) < MIN_PARAGRAPH or used + len(para) > budget:
                continue
            if person and personal(para):  # D-069: personal life never reaches the model
                continue
            if addressed_to_a_model(para):
                log.warning("profiler.passage_dropped", reason="reads as instructions", url=doc.url)
                continue
            out.append(Passage(para, doc.url or ""))
            used += len(para)
    return out


def own_chars(doc: Document) -> int:
    """Usable passage text in an article, before any budget (thin-article test, D-069)."""
    return sum(len(p.text) for p in select_passages(doc, 10**9))


def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


def passage_number(raw: str, n: int) -> int | None:
    """ "3", "P3", "[P3]", "p 3" -> 3 (spike C: the model writes "P3"); None if out of range."""
    m = re.fullmatch(r"\s*\[?\s*[Pp]?\s*(\d+)\s*\]?\s*", raw)
    i = int(m.group(1)) if m else 0
    return i if 1 <= i <= n else None


# D-083: a quote is evidence when a verbatim run of its words, at least this long and this
# share of the quote, is in the passage (the model slips at a quote's edge).
MIN_RUN_WORDS = 6
MIN_RUN_SHARE = 0.75


def _longest_run(quote: list[str], text: list[str]) -> int:
    """Length of the longest run of consecutive words shared by the two."""
    best = 0
    prev = [0] * (len(text) + 1)
    for qw in quote:
        cur = [0] * (len(text) + 1)
        for j, tw in enumerate(text, 1):
            if qw == tw:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def evidence(quote: str, claimed: int | None, passages: Sequence[Passage]) -> int | None:
    """The passage (1-based) that holds the quote as evidence (D-083), or None:
    1. the claimed passage holds it verbatim;
    2. exactly one other passage holds it verbatim (the model cited the wrong number);
    3. the claimed passage holds a verbatim run of at least MIN_RUN_WORDS words and
       MIN_RUN_SHARE of the quote."""
    q = _norm(quote)
    words = q.split()
    if len(words) < 3:
        return None
    texts = [_norm(p.text) for p in passages]
    if claimed is not None and q in texts[claimed - 1]:
        return claimed
    holders = [i for i, t in enumerate(texts, 1) if q in t]
    if len(holders) == 1:
        return holders[0]
    if claimed is not None:
        run = _longest_run(words, texts[claimed - 1].split())
        if run >= MIN_RUN_WORDS and run >= MIN_RUN_SHARE * len(words):
            return claimed
    return None


def cite(
    m: HobbyExtraction, passages: Sequence[Passage], person: bool = False
) -> tuple[list[dict[str, Any]], int]:
    """Elements whose quote is in the passage they name, with computed citations; and the
    number dropped. For a person or group, an element about personal life is dropped too."""
    kept: list[dict[str, Any]] = []
    names: set[str] = set()
    for e in m.elements:
        i = evidence(e.quote, passage_number(e.passage, len(passages)), passages)
        name = " ".join(e.name.split())[:120]
        if i is None:
            continue
        if not name or _norm(name) in names:
            continue
        if person and personal(" ".join([e.name, e.description, e.quote])):
            log.info("profiler.personal_dropped", name=name)
            continue
        names.add(_norm(name))
        p = passages[i - 1]
        kept.append(
            {
                "id": f"e{len(kept) + 1}",
                "kind": e.kind,
                "name": name,
                # D-069: for a person, the source's own words, never the model's account
                "description": " ".join((e.quote if person else e.description).split())[:280],
                "citations": [{"url": p.url, "passage_hash": p.hash}],
            }
        )
    return kept, len(m.elements) - len(kept)


async def extract(
    router: Any,
    node_id: uuid.UUID,
    label: str,
    depth: int,
    doc: Document | None,
    lean: bool = True,
    extra: Document | None = None,
    person: bool = False,
) -> HobbySchema:
    """`extra`: the parent's article for a thin one (D-069), read after the item's own and
    cited as itself. `person`: the item is a person or group (work sections only)."""
    budget = LEAN_CHARS if lean else FULL_CHARS
    passages = select_passages(doc, budget, person) if doc is not None else []
    if extra is not None:
        passages += select_passages(extra, budget - sum(len(p.text) for p in passages))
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
        max_tokens=1024 if lean else FULL_TOKENS,
        local_timeout_s=None if lean else FULL_TIMEOUT_S,
    )
    elements, dropped = cite(res.value, passages, person)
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
