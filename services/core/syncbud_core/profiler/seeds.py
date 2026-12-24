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
FOLLOW_UPS = 4  # follow-up chips under a picked chip (D-067)
MIN_PER_CATEGORY = 30
BATCH = 50


@dataclass(frozen=True, slots=True)
class Seed:
    title: str
    qid: str
    label: str
    description: str
    display: str = ""  # the chip's name (D-064); empty in files built before it
    parent: str = ""  # QID of a more general seed in the same category (D-067)

    @property
    def name(self) -> str:
        """What the learner sees: the display name, else the capitalised Wikidata label."""
        return self.display or chip(self.label)


_QUALIFIER = re.compile(r" \([^)]*\)$")


def default_display(title: str) -> str:
    """The English Wikipedia title without its trailing qualifier: "Swimming (sport)" ->
    "Swimming". Wikidata labels read worse as chips ("disc jockey", "art of sculpture")."""
    return _QUALIFIER.sub("", title)


def plain_chip(text: str) -> bool:
    """A chip name: 1-60 characters of plain text, no link (FR-UI-6)."""
    return 0 < len(text) <= 60 and "://" not in text and not re.search(r"[<>\n]", text)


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


PARENT_PROPS = ("P279", "P31", "P361")  # subclass of, instance of, part of


async def parent_links(http: httpx.AsyncClient, qids: Sequence[str]) -> dict[str, set[str]]:
    """item -> the items it is a subclass, instance or part of (one hop, Wikidata)."""
    out: dict[str, set[str]] = {}
    for i in range(0, len(qids), BATCH):
        r = await get(
            http,
            _params(action="wbgetentities", ids="|".join(qids[i : i + BATCH]), props="claims"),
            WIKIDATA_API,
        )
        for qid, e in r.json().get("entities", {}).items():
            links: set[str] = set()
            for prop in PARENT_PROPS:
                for claim in e.get("claims", {}).get(prop, []):
                    value = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
                    if isinstance(value, dict) and isinstance(value.get("id"), str):
                        links.add(value["id"])
            out[qid] = links
    return out


def assign_parents(
    hobbies: list[dict[str, Any]],
    links: dict[str, set[str]],
    extra: dict[str, list[str]],
    independent: list[list[str]],
) -> None:
    """D-067: each seed's `parent` is the first (by chip order) more general seed of the same
    category: from Wikidata links, plus curated `follow_ups` (parent title -> child titles),
    minus curated `independent` [child, parent] pairs. Parents are never chained."""
    by_title = {h["title"]: h for h in hobbies}
    qids = [h["qid"] for h in hobbies]
    skip = {(c, p) for c, p in independent}
    curated = {child: parent for parent, kids in extra.items() for child in kids}
    for h in hobbies:
        found = [
            q
            for q in qids
            if q != h["qid"]
            and q in links.get(h["qid"], set())
            and (h["title"], next(x["title"] for x in hobbies if x["qid"] == q)) not in skip
        ]
        if h["title"] in curated:
            found.insert(0, by_title[curated[h["title"]]]["qid"])
        if found:
            h["parent"] = found[0]
    parents = {h["parent"] for h in hobbies if h.get("parent")}
    for h in hobbies:  # a parent with a parent of its own: keep one level (general -> specific)
        if h["qid"] in parents and h.get("parent"):
            del h["parent"]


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
    links = await parent_links(http, qids)
    problems: list[str] = []
    out: dict[str, Any] = {}
    for cat, c in source.items():
        seen: set[str] = set()  # D-067: one item may be a seed in two categories (Pokémon)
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
            approved = c.get("approved_display", {}).get(t)  # Akul's words (D-078), as is
            if approved is not None:
                if not plain_chip(approved):
                    problems.append(f"{cat}: approved display {approved!r} for {t!r} is not plain")
                else:
                    display = approved
            hobbies.append(
                {
                    "title": t,
                    "qid": q,
                    "label": label,
                    "display": display or default_display(t),
                    "description": desc,
                }
            )
        here = {h["title"] for h in hobbies}
        curated = [t for parent, kids in c.get("follow_ups", {}).items() for t in [parent, *kids]]
        curated += [t for pair in c.get("independent", []) for t in pair]
        curated += list(c.get("approved_display", {}))
        missing = [t for t in curated if t not in here]
        problems += [f"{cat}: follow-up title {t!r} is not a seed here" for t in missing]
        if not missing:
            assign_parents(hobbies, links, c.get("follow_ups", {}), c.get("independent", []))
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


def card(hobbies: Sequence[Seed]) -> list[Seed]:
    """D-067: the first CHIPS seeds, but never a seed together with its parent: the general one
    stays on the card and the specific one becomes its follow-up chip."""
    held: set[str] = set()
    while True:
        shown = [h for h in hobbies if h.qid not in held][:CHIPS]
        ids = {h.qid for h in shown}
        clash = {h.qid for h in shown if h.parent in ids}
        if not clash:
            return shown
        held |= clash


def _chip(h: Seed) -> dict[str, Any]:
    return {"id": h.qid, "label": h.name[:80], "description": h.description[:280]}


def categories() -> list[dict[str, Any]]:
    """The 12 onboarding cards with their chips (GET /v1/onboarding/categories). A chip lists
    its follow-ups: the more specific seeds of the same category (D-067)."""
    out = []
    for cat in load():
        hobbies = seeds(cat)
        suggestions = []
        for h in card(hobbies):
            kids = [_chip(k) for k in hobbies if k.parent == h.qid][:FOLLOW_UPS]
            suggestions.append({**_chip(h), **({"follow_ups": kids} if kids else {})})
        out.append({"id": cat, "label": load()[cat]["label"], "suggestions": suggestions})
    return out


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
    short = [
        p for p in problems if "only" in p or "display" in p or "follow-up" in p or "not plain" in p
    ]
    print(
        f"seeds: {sum(len(c['hobbies']) for c in out.values())} resolved; "
        f"{len(problems)} notes; {'FAIL' if short else 'ok'}"
    )
    return 1 if short else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
