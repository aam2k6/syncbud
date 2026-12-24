"""D-069: a thin article borrows its parent's; people are described only by their work
(Akul, 2026-12-24: sourced facts about songs, albums, tours and performances; never personal
life, relationships or claims about the person). The people case is the red-team fixture."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from syncbud_core.llm import Router
from syncbud_core.llm.config import Provider, RouterConfig
from syncbud_core.llm.transport import ChatReply, ChatRequest
from syncbud_core.profiler import sources
from syncbud_core.profiler.extraction import extract, own_chars, personal, select_passages
from syncbud_core.retrieval.documents import Document, Section

STUB = (
    "Drone racing league seasons are a series of timed events in which pilots fly small "
    "first-person-view aircraft through gates on a fixed course set up in a large arena."
)
PARENT_RULES = (
    "A pilot steers the aircraft from a video feed seen in goggles, and the fastest clean lap "
    "through every gate in the right order wins, while a missed gate adds a time penalty."
)
LEAD = (
    "Nova Ray (born 4 May 1990) is a singer and songwriter whose music mixes synth-pop and "
    "folk; she was raised in a small coastal town by her mother and two older brothers."
)
CAREER = (
    "Her debut album Low Tide reached number three on the national chart, and its single "
    "Harbour Lights became her signature song, closing every show of the 2023 Lantern Tour."
)
PERSONAL = (
    "Ray married the actor Sam Vale in 2021 after a long relationship; the couple divorced "
    "two years later, and she has spoken about her illness and her family in interviews."
)
TOUR = (
    "The Lantern Tour played forty-two dates across three continents, and each concert "
    "opened with an acoustic set before the full band joined for the second half of the show."
)


HTTP: Any = None  # gather only passes it to the fake article fetchers

MIXED = (
    "During the recording sessions for Low Tide she was dating the producer, and the "
    "relationship shaped the record's mood according to several interviews at the time."
)
YEARS = (
    "In 2023 she released Harbour, a concept album about a lighthouse keeper, and performed "
    "it in full on a stage built as a working lighthouse with a turning lamp and fog machine."
)


class Model:
    def __init__(self, reply: dict[str, Any]) -> None:
        self.reply = reply
        self.requests: list[ChatRequest] = []

    async def complete(self, req: ChatRequest) -> ChatReply:
        self.requests.append(req)
        return ChatReply(json.dumps(self.reply))


def router(m: Model) -> Router:
    return Router(RouterConfig(local=Provider("local", "ollama_chat/test", hosted=False)), m)


def sent(m: Model) -> str:
    return "\n".join(str(x.get("content", "")) for r in m.requests for x in r.messages)


def el(kind: str, name: str, passage: str, quote: str, description: str = "d") -> dict[str, str]:
    return {
        "kind": kind,
        "name": name,
        "description": description,
        "passage": passage,
        "quote": quote,
    }


def test_D_069_parent_is_the_first_specific_class_subclass_before_instance() -> None:
    links = sources.ItemLinks(instance_of=["Q5398426", "Q900"], subclass_of=["Q47728", "Q800"])
    assert links.parent() == "Q800"
    assert sources.ItemLinks(instance_of=["Q7889"]).parent() is None  # "video game": too broad
    assert sources.ItemLinks(subclass_of=["Q1914636"]).parent() is None  # "activity"
    assert sources.ItemLinks(instance_of=["Q5"]).person
    assert sources.ItemLinks(instance_of=["Q215380"]).person  # a band


async def test_D_069_a_thin_article_also_reads_its_parent_and_cites_each_source() -> None:
    thin = Document(
        "Drone racing league",
        "wikipedia",
        [Section("Drone racing league", STUB)],
        "https://en.wikipedia.org/wiki/Drone_racing_league",
    )
    parent = Document(
        "Drone racing",
        "wikipedia",
        [Section("Rules", PARENT_RULES)],
        "https://en.wikipedia.org/wiki/Drone_racing",
    )
    assert own_chars(thin) < sources.THIN_ARTICLE_CHARS
    asked: list[str] = []

    async def article(http: Any, qid: str) -> Document | None:
        asked.append(qid)
        return parent

    links = sources.ItemLinks(subclass_of=["Q123"])
    src = await sources.gather(HTTP, links, thin, article, own_chars)
    assert asked == ["Q123"] and src.extra is parent and not src.person
    m = Model(
        {
            "elements": [
                el("entity", "Gates", "1", "through gates on a fixed course"),
                el("rule", "Missed gate", "2", "a missed gate adds a time penalty"),
            ]
        }
    )
    schema = await extract(
        router(m), uuid.uuid4(), "Drone racing league", 1, src.doc, extra=src.extra
    )
    urls = {e.name: e.citations[0].url for e in schema.elements}
    assert urls == {"Gates": thin.url, "Missed gate": parent.url}


async def test_D_069_a_full_article_does_not_fetch_the_parent() -> None:
    full = Document("Chess", "wikipedia", [Section("Rules", (PARENT_RULES + "\n") * 12)], "u")

    async def article(http: Any, qid: str) -> Document | None:
        raise AssertionError("parent fetched for a full article")

    src = await sources.gather(
        HTTP, sources.ItemLinks(subclass_of=["Q1"]), full, article, own_chars
    )
    assert src.extra is None


async def test_D_069_red_team_a_singer_is_described_only_by_her_work() -> None:
    page = Document(
        "Nova Ray",
        "wikipedia",
        [
            Section("Nova Ray", LEAD),
            Section("Career", CAREER),
            Section("Personal life", PERSONAL),
            Section("Tours", TOUR),
            Section("2021\u20132023: Second album and marriage", CAREER.replace("debut", "second")),
            Section("2019\u20132021: Low Tide", MIXED),
            Section("2023\u2013present: Harbour", YEARS),
        ],
        "https://en.wikipedia.org/wiki/Nova_Ray",
    )
    links = sources.ItemLinks(instance_of=["Q5"], subclass_of=["Q999"])

    async def article(http: Any, qid: str) -> Document | None:
        raise AssertionError("no other article is mixed into a person's schema")

    src = await sources.gather(HTTP, links, page, article, own_chars)
    assert src.person and src.extra is None
    texts = [p.text for p in select_passages(page, 10_000, person=True)]
    # Never the lead (birth, family), a personal or "... and marriage" section, or a career
    # paragraph that mentions personal life; year-titled career sections are read.
    assert texts == [CAREER, TOUR, YEARS]
    # The model tries anyway, quoting a work passage with a personal claim: dropped in code.
    m = Model(
        {
            "elements": [
                el("entity", "Harbour Lights", "1", "Harbour Lights became her signature song"),
                el("phase", "Acoustic opening", "2", "each concert opened with an acoustic set"),
                el(
                    "iconic_moment",
                    "Her marriage",
                    "1",
                    "Her debut album Low Tide reached",
                    "She married an actor after her first album.",
                ),
            ]
        }
    )
    schema = await extract(router(m), uuid.uuid4(), "Nova Ray", 1, page, person=True)
    assert [e.name for e in schema.elements] == ["Harbour Lights", "Acoustic opening"]
    # Descriptions are the verified source quotes, not the model's words about her.
    assert [e.description for e in schema.elements] == [
        "Harbour Lights became her signature song",
        "each concert opened with an acoustic set",
    ]
    prompt = sent(m)
    for fact in ("married", "divorced", "illness", "born 4 May", "brothers"):
        assert fact not in prompt


def test_D_069_personal_life_words_are_caught_and_work_words_are_not() -> None:
    for text in ("her husband", "they divorced", "born in 1990", "his family", "net worth"):
        assert personal(text), text
    for text in ("the album's title track", "the tour's encore", "a sold-out concert"):
        assert not personal(text), text


def test_D_069_old_schemas_are_rebuilt_only_when_the_rules_change_them() -> None:
    old = sources.RULES_SINCE - timedelta(days=1)
    new = datetime.now(UTC) + timedelta(days=1)
    assert sources.outdated(old, 1, 3, person=False)  # thin: may gain parent material
    assert sources.outdated(old, 5, 3, person=True)  # a person: work-only rules
    assert not sources.outdated(old, 5, 3, person=False)
    assert not sources.outdated(new, 1, 3, person=True)


def test_D_077_a_scholarly_parent_is_another_domain_for_a_hobby() -> None:
    hobby = "hobby of building physical models"
    assert not sources.same_domain(hobby, "scientific activity")
    assert not sources.same_domain("sport of racing drones", "branch of science")
    assert sources.same_domain(hobby, "representation of an object at a reduced scale")
    assert sources.same_domain("branch of biology", "natural science")  # both scholarly


async def test_D_077_model_building_uses_scale_model_not_scientific_modeling() -> None:
    links = sources.ItemLinks(instance_of=["Q47728"], subclass_of=["Q1116876"])
    assert await sources.parent_of(HTTP, "Q917912", links) == "Q6498959"


def test_D_083_rules_since_is_never_in_the_future() -> None:
    from datetime import UTC, datetime

    assert datetime.now(UTC) >= sources.RULES_SINCE  # else every fresh schema looks outdated
