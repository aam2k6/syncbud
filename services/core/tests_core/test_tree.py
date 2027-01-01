"""FR-INT-2: L0 category -> L1 hobby -> L2 sub-interests from Wikidata and category trees."""

from __future__ import annotations

import httpx
from syncbud_core.profiler.tree import MAX_CHILDREN, build, depth, is_interest

LABELS = {"Q1": "Knitting", "Q2": "Knitting stitch", "Q3": "Cable knitting", "Q4": "Purl"}


def wiki(
    part_of: list[str],
    has_part: list[str],
    category: list[dict[str, object]] | None,
    own_categories: list[str] = (),  # type: ignore[assignment]
    fallback: list[dict[str, object]] | None = None,
) -> httpx.MockTransport:
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        p = dict(req.url.params)
        calls.append(p.get("action", "") + ":" + p.get("list", p.get("prop", "")))
        if p.get("list") == "search":
            assert p["srsearch"] == "haswbstatement:P361=Q1|P179=Q1|P8345=Q1"
            return httpx.Response(200, json={"query": {"search": [{"title": q} for q in part_of]}})
        if p.get("action") == "wbgetclaims":
            claims = [{"mainsnak": {"datavalue": {"value": {"id": q}}}} for q in has_part]
            return httpx.Response(200, json={"claims": {"P527": claims}})
        if p.get("action") == "wbgetentities" and p.get("props") == "sitelinks":
            return httpx.Response(
                200, json={"entities": {"Q1": {"sitelinks": {"enwiki": {"title": "Knitting"}}}}}
            )
        if p.get("action") == "wbgetentities":
            ents = {q: {"labels": {"en": {"value": LABELS[q]}}} for q in p["ids"].split("|")}
            return httpx.Response(200, json={"entities": ents})
        if p.get("list") == "categorymembers":
            members = category if p["cmtitle"] == "Category:Knitting" else fallback
            return httpx.Response(200, json={"query": {"categorymembers": members or []}})
        if p.get("prop") == "categories":
            cats = [{"title": f"Category:{c}"} for c in own_categories]
            return httpx.Response(200, json={"query": {"pages": [{"categories": cats}]}})
        raise AssertionError(f"unexpected {req.url}")

    return httpx.MockTransport(handler)


def sub(t: str) -> dict[str, object]:
    return {"ns": 14, "title": f"Category:{t}"}


def page(t: str) -> dict[str, object]:
    return {"ns": 0, "title": t}


def test_FR_INT_2_bookkeeping_people_and_dates_are_not_sub_interests() -> None:
    for bad in [
        "Knitting by country",
        "Badminton by populated place",
        "Lists of knitting topics",
        "Chess players",
        "Arsenal F.C.-related lists",
        "Taylor Swift album covers",
        "2019 in knitting",
        "Things named after Taylor Swift",
    ]:
        assert not is_interest(bad), bad
    for good in ["Knitting stitches", "Doubles badminton", "Go equipment", "Chess strategy"]:
        assert is_interest(good), good


async def test_FR_INT_2_wikidata_children_come_first_then_category_subcats() -> None:
    cats = [sub("Knitting stitches"), sub("Knitting by country"), sub("Knitting"), page("Purl")]
    async with httpx.AsyncClient(transport=wiki(["Q2", "Q1"], ["Q3"], cats)) as http:
        root = await build(http, "Arts & crafts", "Knitting", "Q1")
    hobby = root.children[0]
    assert (root.depth, root.label, hobby.depth, hobby.qid) == (0, "Arts & crafts", 1, "Q1")
    assert [(c.label, c.source, c.depth) for c in hobby.children] == [
        ("Knitting stitch", "wikidata", 2),
        ("Cable knitting", "wikidata", 2),
        ("Knitting stitches", "category", 2),
        ("Purl", "category", 2),  # fewer than 4 subcategories: articles are used too
    ]
    assert depth(root) == 2


async def test_FR_INT_2_articles_are_skipped_when_subcategories_suffice() -> None:
    cats = [sub(f"Knitting part {i}") for i in range(4)] + [page("A cat named Knitting")]
    async with httpx.AsyncClient(transport=wiki([], [], cats)) as http:
        root = await build(http, "Arts & crafts", "Knitting", "Q1")
    assert "A cat named Knitting" not in [c.label for c in root.children[0].children]


async def test_FR_INT_2_no_topic_category_uses_one_that_names_the_hobby() -> None:
    t = wiki([], [], None, ["Knitted garments", "Textile arts", "1900s crafts"], [sub("Jumpers")])
    async with httpx.AsyncClient(transport=t) as http:
        root = await build(http, "Arts & crafts", "Knitting", "Q1")
    # "Knitted garments" shares no word with "Knitting"; nothing names the hobby: no children
    assert root.children[0].children == []
    t = wiki(
        [], [], None, ["Knitting in the UK", "Textile arts"], [sub("Jumpers"), sub("Knitting")]
    )
    async with httpx.AsyncClient(transport=t) as http:
        root = await build(http, "Arts & crafts", "Knitting", "Q1")
    assert [c.label for c in root.children[0].children] == ["Jumpers"]  # never itself


async def test_FR_INT_2_children_are_capped_and_free_text_waits_for_the_drawer() -> None:
    cats = [sub(f"Knitting style {i}") for i in range(30)]
    async with httpx.AsyncClient(transport=wiki([], [], cats)) as http:
        root = await build(http, "Arts & crafts", "Knitting", "Q1")
        free = await build(http, "Arts & crafts", "knitting with my gran", None)
    assert len(root.children[0].children) == MAX_CHILDREN
    assert free.children[0].source == "free_text" and free.children[0].children == []
    assert depth(free) == 1
