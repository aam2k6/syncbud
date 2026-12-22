from __future__ import annotations

import json
import uuid

import httpx
import pytest
from syncbud_core.retrieval import wikipedia
from syncbud_core.retrieval.chunking import chunk_document
from syncbud_core.retrieval.documents import (
    MAX_UPLOAD_BYTES,
    Document,
    Section,
    UploadError,
    parse_upload,
)
from syncbud_core.retrieval.embed import DIM, HashEmbedder, OverlapReranker, cosine
from syncbud_core.retrieval.fusion import rrf
from syncbud_core.retrieval.search import InMemoryChunkStore, StoredChunk, hybrid_search


def _pdf(text: str) -> bytes:
    """A minimal one-page PDF with one line of text (Helvetica)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def test_FR_AIM_1_markdown_upload_keeps_headings() -> None:
    md = b"# Priors\nA prior is a belief.\n\n## Likelihood\nHow likely the data is.\n```\n# not a heading\n```\n"
    doc = parse_upload("notes.md", md)
    assert doc.kind == "markdown" and doc.headings == ["Priors", "Likelihood"]
    assert doc.sections[1].text.endswith("```")


def test_FR_AIM_1_pdf_upload() -> None:
    doc = parse_upload("paper.pdf", _pdf("Bayes theorem updates a prior"))
    assert doc.kind == "pdf" and "Bayes theorem" in doc.sections[0].text


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("big.txt", b"x" * (MAX_UPLOAD_BYTES + 1), "10 MB"),
        ("x.exe", b"MZ\x90\x00\x03\x00\x00\x00", "Only PDF"),
        ("fake.pdf", b"%PDF-1.4 garbage", "could not be read"),
        ("empty.txt", b"   ", "empty"),
    ],
)
def test_FR_AIM_1_uploads_are_checked(name: str, data: bytes, message: str) -> None:
    with pytest.raises(UploadError, match=message):
        parse_upload(name, data)


def test_upload_type_is_sniffed_not_trusted() -> None:
    assert parse_upload("notes.pdf", b"plain words").kind == "text"


def test_chunking_overlaps_and_is_stable() -> None:
    para = " ".join(f"word{i}" for i in range(120))
    doc = Document("T", "text", [Section("H", "\n\n".join([para] * 4))])
    chunks = chunk_document(doc, max_chars=1000, overlap=150)
    assert len(chunks) >= 3 and all(len(c.text) <= 1300 for c in chunks)
    assert [c.id for c in chunks] == [
        c.id for c in chunk_document(doc, max_chars=1000, overlap=150)
    ]
    long = Document("T", "text", [Section("H", "x " * 3000)])
    assert all(len(c.text) <= 1000 for c in chunk_document(long))


def test_rrf_is_deterministic_with_ties() -> None:
    tie = round(1 / 61 + 1 / 62, 9)
    assert rrf([["a", "b"], ["b", "a"]]) == [("a", tie), ("b", tie)]
    assert [d for d, _ in rrf([["b"], ["a"]])] == ["a", "b"]
    assert rrf([["x", "y", "z"], ["y"]])[0][0] == "y"


async def test_hash_embedder_is_deterministic() -> None:
    e = HashEmbedder()
    a, b, c = await e.embed(["Bayes' theorem", "Bayes theorem", "pasta recipes"])
    assert len(a) == DIM and cosine(a, b) > 0.85 > cosine(a, c)
    assert a == (await e.embed(["Bayes' theorem"]))[0]


async def test_FR_AIM_1_hybrid_search_ranks_relevant_chunks() -> None:
    store, scope = InMemoryChunkStore(), uuid.uuid4()
    doc = Document(
        "Bayes",
        "wikipedia",
        [
            Section("Intro", "Bayes theorem relates a prior and a likelihood to a posterior."),
            Section("History", "Thomas Bayes was an English minister."),
            Section("Cooking", "Pasta is boiled in salted water."),
        ],
        url="https://en.wikipedia.org/wiki/Bayes",
    )
    chunks = chunk_document(doc)
    emb = HashEmbedder()
    vecs = await emb.embed([c.text for c in chunks])
    await store.add(scope, [StoredChunk(c, "d1", doc.title, doc.url) for c in chunks], vecs)
    await store.add(
        scope, [StoredChunk(c, "d1", doc.title, doc.url) for c in chunks], vecs
    )  # idempotent
    hits = await hybrid_search(
        store, emb, OverlapReranker(), scope, "posterior from prior and likelihood", k=2
    )
    assert hits[0].heading == "Intro" and len(hits) == 2
    assert hits == await hybrid_search(
        store, emb, OverlapReranker(), scope, "posterior from prior and likelihood", k=2
    )
    assert await hybrid_search(store, emb, None, uuid.uuid4(), "anything") == []


SEARCH = {"query": {"search": [{"title": "Bayes' theorem"}, {"title": "Prior probability"}]}}
EXTRACT = {
    "query": {
        "pages": [
            {
                "title": "Bayes' theorem",
                "extract": "Intro text.\n\n== Statement ==\nP(A|B) = ...\n\n== References ==\nRef list\n",
            }
        ]
    }
}


async def test_FR_AIM_1_wikipedia_client() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(
            200, json=SEARCH if req.url.params.get("list") == "search" else EXTRACT
        )

    async with wikipedia.client(httpx.MockTransport(handler)) as http:
        titles = await wikipedia.search(http, "bayes")
        docs = await wikipedia.extracts(http, titles[:1])
    assert titles == ["Bayes' theorem", "Prior probability"]
    assert docs[0].headings == ["Statement"] and docs[0].url.endswith("Bayes'_theorem")  # type: ignore[union-attr]
    assert all("Ref list" not in s.text for s in docs[0].sections)
    assert seen[0].headers["User-Agent"] == wikipedia.DEFAULT_UA


def test_D_005_user_agent_is_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SYNCBUD_HTTP_USER_AGENT", "SyncBud/1 (ops contact)")
    assert wikipedia.user_agent() == "SyncBud/1 (ops contact)"


@pytest.mark.parametrize(
    ("aim", "query"),
    [
        ("Understand Bayes' theorem", "Bayes' theorem"),
        ("How binary search works", "binary search"),
        ("How does compound interest work?", "compound interest"),
        ("I want to understand how vaccines work", "vaccines"),
        ("What is entropy", "entropy"),
        ("Learn about supply and demand", "supply and demand"),
        ("Recursion in Python", "Recursion in Python"),
        ("How to", "How to"),
    ],
)
def test_FR_AIM_1_search_query_keeps_the_topic(aim: str, query: str) -> None:
    from syncbud_core.retrieval.wikipedia import search_query

    assert search_query(aim) == query


async def test_FR_AIM_1_wikipedia_retries_once_after_429(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    slept: list[float] = []

    async def fake_sleep(s: float) -> None:
        slept.append(s)

    monkeypatch.setattr("syncbud_core.retrieval.wikipedia.asyncio.sleep", fake_sleep)

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "120"})
        return httpx.Response(200, json={"query": {"search": [{"title": "Bayes' theorem"}]}})

    async with wikipedia.client(httpx.MockTransport(handler)) as http:
        assert await wikipedia.search(http, "bayes") == ["Bayes' theorem"]
    assert len(calls) == 2 and slept == [wikipedia.RETRY_AFTER_MAX_S]  # capped wait

    def always(req: httpx.Request) -> httpx.Response:
        return httpx.Response(429)

    async with wikipedia.client(httpx.MockTransport(always)) as http:
        with pytest.raises(httpx.HTTPStatusError):
            await wikipedia.search(http, "bayes")


async def test_FR_AIM_1_wikipedia_retries_once_after_a_network_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    slept: list[float] = []

    async def fake_sleep(s: float) -> None:
        slept.append(s)

    monkeypatch.setattr("syncbud_core.retrieval.wikipedia.asyncio.sleep", fake_sleep)

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        if len(calls) == 1:
            raise httpx.ConnectTimeout("timed out", request=req)
        return httpx.Response(200, json={"query": {"search": [{"title": "Big O notation"}]}})

    async with wikipedia.client(httpx.MockTransport(handler)) as http:
        assert await wikipedia.search(http, "Big-O notation") == ["Big O notation"]
    assert len(calls) == 2 and slept == [wikipedia.NETWORK_RETRY_S]

    def down(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=req)

    async with wikipedia.client(httpx.MockTransport(down)) as http:
        with pytest.raises(httpx.ConnectError):
            await wikipedia.search(http, "Big-O notation")


BUSY = {"error": {"code": "cirrussearch-too-busy-error", "info": "Search is currently too busy."}}


async def test_FR_AIM_1_wikipedia_busy_error_in_a_200_is_retried_then_raised(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # photosynthesis and linear-regression (2026-12-21): a 200 with this body was read as
    # "no results" and the aims compiled with no sources, silently.
    slept: list[float] = []

    async def fake_sleep(s: float) -> None:
        slept.append(s)

    monkeypatch.setattr("syncbud_core.retrieval.wikipedia.asyncio.sleep", fake_sleep)
    replies = [BUSY, {"query": {"search": [{"title": "Photosynthesis"}]}}]

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=replies.pop(0))

    async with wikipedia.client(httpx.MockTransport(handler)) as http:
        assert await wikipedia.search(http, "photosynthesis") == ["Photosynthesis"]
    assert slept == [5.0]

    def busy(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=BUSY)

    async with wikipedia.client(httpx.MockTransport(busy)) as http:
        with pytest.raises(wikipedia.WikipediaAPIError, match="too-busy"):
            await wikipedia.search(http, "photosynthesis")

    def other(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": {"code": "badvalue"}})

    slept.clear()
    async with wikipedia.client(httpx.MockTransport(other)) as http:
        with pytest.raises(ValueError):  # grounding degrades on ValueError and logs it
            await wikipedia.search(http, "photosynthesis")
    assert slept == []  # not a busy code: no retry


def test_FR_AIM_1_cassettes_never_record_api_errors() -> None:
    assert wikipedia.recordable(200, '{"query": {"search": []}}')
    assert not wikipedia.recordable(200, json.dumps(BUSY))
    assert not wikipedia.recordable(429, "")
    assert not wikipedia.recordable(200, "<html>")


async def test_FR_AIM_1_D_025_picks_the_best_title_match_never_a_disambiguation_page() -> None:
    from syncbud_core.retrieval.embed import HashEmbedder
    from syncbud_core.retrieval.grounding import pick_pages

    e = HashEmbedder()
    hits = ["Python syntax and semantics", "Recursion (computer science)", "Python (language)"]
    assert await pick_pages(e, "recursion", hits) == ["Recursion (computer science)"]
    hits = ["Supply and Demand (disambiguation)", "Supply and demand"]
    assert await pick_pages(e, "supply and demand", hits) == ["Supply and demand"]
    assert await pick_pages(e, "x", ["Only page"]) == ["Only page"]
    assert await pick_pages(e, "x", []) == []


async def test_FR_AIM_1_D_027_the_main_topic_page_wins() -> None:
    from syncbud_core.retrieval.embed import HashEmbedder
    from syncbud_core.retrieval.grounding import pick_pages

    e = HashEmbedder()
    hits = ["Cancer vaccine", "Vaccine", "Trained immunity"]
    assert await pick_pages(e, "vaccines train the immune system", hits) == ["Vaccine"]
    hits = ["Search", "Binary search tree", "Binary search"]
    assert await pick_pages(e, "binary search", hits) == ["Binary search"]
    hits = ["Python syntax and semantics", "Recursion (computer science)"]
    assert await pick_pages(e, "Recursion in Python", hits) == ["Recursion (computer science)"]
    hits = ["Big O in probability notation", "Big O notation"]
    assert await pick_pages(e, "Big-O notation", hits) == ["Big O notation"]
