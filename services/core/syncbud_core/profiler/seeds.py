"""FR-HOB-2: curated onboarding seeds, resolved to Wikidata items.

`data/seeds/hobby_seeds.src.yaml` holds exact English Wikipedia titles per category (curated,
DRAFT for Akul). `python -m syncbud_core.profiler.seeds` resolves them through Wikipedia page
props (redirects followed) to Wikidata items, labels and short descriptions, drops
disambiguation pages and repeated items, and writes `hobby_seeds.yaml`. No model is involved.
"""

from __future__ import annotations

import asyncio
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import httpx
import yaml

from ..retrieval.wikipedia import client, get
from .linking import WIKIDATA_API, WIKIPEDIA_API, _params, describe

SOURCE = Path(__file__).resolve().parents[4] / "data" / "seeds" / "hobby_seeds.src.yaml"
RESOLVED = Path(__file__).parent / "data" / "hobby_seeds.yaml"  # shipped with the package
CHIPS = 12  # onboarding cards show the first 12 seeds; search covers all of them
MIN_PER_CATEGORY = 30
BATCH = 50


@dataclass(frozen=True, slots=True)
class Seed:
    title: str
    qid: str
    label: str
    description: str
    display: str = ""  # the chip's name (D-064); empty in files built before it

    @property
    def name(self) -> str:
        """What the learner sees: the display name, else the capitalised Wikidata label."""
        return self.display or chip(self.label)


_QUALIFIER = re.compile(r" \([^)]*\)$")


def default_display(title: str) -> str:
    """The English Wikipedia title without its trailing qualifier: "Swimming (sport)" ->
    "Swimming". Wikidata labels read worse as chips ("disc jockey", "art of sculpture")."""
    return _QUALIFIER.sub("", title)


def valid_display(display: str, names: Sequence[str]) -> bool:
    """A display override is one of the item's own names (title, label, an English alias), or
    one name with another in brackets: "Football (soccer)" from the aliases football, soccer."""
    known = {n.casefold() for n in names if n}
    if display.casefold() in known:  # a name as is, e.g. the full Wikipedia title
        return True
    m = re.fullmatch(r"(.+?) \((.+)\)", display)
    parts = [m.group(1), m.group(2)] if m else [display]
    return all(part.casefold() in known for part in parts)


async def aliases(http: httpx.AsyncClient, qids: Sequence[str]) -> dict[str, list[str]]:
    """English aliases per item (for checking display overrides)."""
    out: dict[str, list[str]] = {}
    for i in range(0, len(qids), BATCH):
        r = await get(
            http,
            _params(
                action="wbgetentities",
                ids="|".join(qids[i : i + BATCH]),
                props="aliases",
                languages="en",
            ),
            WIKIDATA_API,
        )
        for qid, e in r.json().get("entities", {}).items():
            out[qid] = [str(a["value"]) for a in e.get("aliases", {}).get("en", [])]
    return out


async def page_items(http: httpx.AsyncClient, titles: Sequence[str]) -> dict[str, str | None]:
    """title -> Wikidata item (None: missing page or a disambiguation page)."""
    out: dict[str, str | None] = {}
    for i in range(0, len(titles), BATCH):
        chunk = list(titles[i : i + BATCH])
        follow: dict[str, str] = {}
        pages: dict[str, dict[str, Any]] = {}
        cont: dict[str, str] = {}
        for _ in range(20):  # page props come in pieces: follow `continue` to the end
            r = await get(
                http,
                _params(
                    action="query",
                    prop="pageprops",
                    ppprop="wikibase_item|disambiguation",
                    titles="|".join(chunk),
                    redirects="1",
                    **cont,
                ),
                WIKIPEDIA_API,
            )
            body = r.json()
            q = body.get("query", {})
            for step in ("normalized", "redirects"):
                for m in q.get(step, []):
                    follow[str(m["from"])] = str(m["to"])
            raw = q.get("pages", [])
            rows = raw.values() if isinstance(raw, dict) else raw  # formatversion 2: a list
            for p in rows:
                pages.setdefault(str(p.get("title")), {}).update(p.get("pageprops", {}))
            if "continue" not in body:
                break
            cont = {k: str(v) for k, v in body["continue"].items()}
        for t in chunk:
            final, seen = t, set()
            while final in follow and final not in seen:
                seen.add(final)
                final = follow[final]
            props = pages.get(final, {})
            out[t] = None if "disambiguation" in props else props.get("wikibase_item")
    return out


async def resolve(
    http: httpx.AsyncClient, source: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    titles = [t for c in source.values() for t in c["titles"]]
    items = await page_items(http, titles)
    qids = sorted({q for q in items.values() if q})
    info: dict[str, tuple[str, str]] = {}
    for i in range(0, len(qids), BATCH):
        info.update(await describe(http, qids[i : i + BATCH]))
    overridden = sorted(
        {q for c in source.values() for t in c.get("display", {}) if (q := items.get(t))}
    )
    names = await aliases(http, overridden) if overridden else {}
    problems: list[str] = []
    seen: set[str] = set()
    out: dict[str, Any] = {}
    for cat, c in source.items():
        hobbies = []
        for t in c["titles"]:
            q = items.get(t)
            if not q or q not in info:
                problems.append(f"{cat}: {t!r} has no Wikidata item (missing or disambiguation)")
                continue
            if q in seen:
                problems.append(f"{cat}: {t!r} repeats {q}")
                continue
            seen.add(q)
            label, desc = info[q]
            display = c.get("display", {}).get(t)
            if display and not valid_display(display, [t, label, *names.get(q, [])]):
                problems.append(f"{cat}: display {display!r} for {t!r} is not one of its names")
                display = None
            hobbies.append(
                {
                    "title": t,
                    "qid": q,
                    "label": label,
                    "display": display or default_display(t),
                    "description": desc,
                }
            )
        if len(hobbies) < MIN_PER_CATEGORY:
            problems.append(f"{cat}: only {len(hobbies)} resolved (need {MIN_PER_CATEGORY})")
        out[cat] = {"label": c["label"], "hobbies": hobbies}
    return out, problems


@cache
def load() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(RESOLVED.read_text(encoding="utf-8"))
    return data


def seeds(category: str) -> list[Seed]:
    return [Seed(**h) for h in load()[category]["hobbies"]]


def chip(label: str) -> str:
    """Wikidata labels are lowercase by convention ("chess"); chips start with a capital."""
    return label[:1].upper() + label[1:]


def categories() -> list[dict[str, Any]]:
    """The 12 onboarding cards with their first chips (GET /v1/onboarding/categories)."""
    return [
        {
            "id": cat,
            "label": c["label"],
            "suggestions": [
                {
                    "id": h["qid"],
                    "label": Seed(**h).name[:80],
                    "description": h["description"][:280],
                }
                for h in c["hobbies"][:CHIPS]
            ],
        }
        for cat, c in load().items()
    ]


async def main() -> int:
    source = yaml.safe_load(SOURCE.read_text(encoding="utf-8"))
    async with client() as http:
        out, problems = await resolve(http, source)
    for p in problems:
        print("seed:", p, file=sys.stderr)
    header = "# Generated from hobby_seeds.src.yaml by python -m syncbud_core.profiler.seeds\n"
    RESOLVED.write_text(
        header + yaml.safe_dump(out, allow_unicode=True, sort_keys=False, width=100),
        encoding="utf-8",
    )
    short = [p for p in problems if "only" in p or "display" in p]
    print(
        f"seeds: {sum(len(c['hobbies']) for c in out.values())} resolved; "
        f"{len(problems)} notes; {'FAIL' if short else 'ok'}"
    )
    return 1 if short else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
