"""Wikipedia via the MediaWiki Action API (FR-AIM-1): search, then plain-text extracts.

The User-Agent is generic by default and set per deployment with SYNCBUD_HTTP_USER_AGENT
(D-005; Wikimedia asks for a contact in production). Responses are data, never instructions.
Tests and `make eval-smoke` use an HTTP cassette instead of the network.
"""

from __future__ import annotations

import asyncio
import json
import os
import re

import httpx

from .documents import Document, Section

API = "https://en.wikipedia.org/w/api.php"
PAGE = "https://en.wikipedia.org/wiki/"
DEFAULT_UA = "SyncBud/0.1 (open-source learning app)"
MAX_EXTRACT_CHARS = 60_000


def user_agent() -> str:
    return os.environ.get("SYNCBUD_HTTP_USER_AGENT") or DEFAULT_UA


def client(transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": user_agent(), "Accept": "application/json"},
        timeout=httpx.Timeout(10.0),
        transport=transport,
        follow_redirects=False,
    )


_INTENT = re.compile(
    r"^(?:i\s+want\s+to\s+|help\s+me\s+|teach\s+me\s+)?"
    r"(?:(?:really\s+)?understand(?:ing)?|learn(?:ing)?(?:\s+about)?|get\s+better\s+at|"
    r"the\s+basics\s+of|introduction\s+to|intro\s+to|explain|"
    r"what\s+(?:is|are)|why\s+(?:is|are|do|does)|how(?:\s+(?:do|does|to))?)\s+",
    re.IGNORECASE,
)
_TRAIL = re.compile(r"\s+(?:works?|work\s+together|happens?)\s*[?.!]*$", re.IGNORECASE)
_STOP = frozenset({"to", "do", "is", "it", "an", "the", "of", "in", "on", "at", "be", "me"})
_FILLER = re.compile(
    r"\s+(?:with\s+(?:an?\s+)?examples?|for\s+(?:beginners|dummies|kids)|step\s+by\s+step|"
    r"in\s+(?:simple|plain)\s+(?:terms|english|words)|in\s+detail|explained|simply)\s*[?.!]*$",
    re.IGNORECASE,
)


RETRY_AFTER_MAX_S = 30.0  # compiles are background work; one polite wait, then degrade
NETWORK_RETRY_S = 2.0  # one short wait after a connect/read error, then degrade


# MediaWiki reports API errors in the JSON body with HTTP 200 (API:Errors_and_warnings). These
# codes mean "busy, try later"; seen: cirrussearch-too-busy-error while recording (2026-12-21).
BUSY_CODES = frozenset({"maxlag", "ratelimited", "cirrussearch-too-busy-error", "readonly"})


class WikipediaAPIError(ValueError):
    """An error object in a MediaWiki API reply (grounding degrades on ValueError)."""

    retry_after = ""  # the reply's Retry-After, as sent


def api_error(status: int, body: str) -> str | None:
    """The MediaWiki error code of a reply, or None for a usable reply."""
    if status != 200:
        return f"http-{status}"
    try:
        data = json.loads(body)
    except ValueError:
        return "invalid-json"
    err = data.get("error") if isinstance(data, dict) else None
    return str(err.get("code", "unknown")) if isinstance(err, dict) else None


def recordable(status: int, body: str) -> bool:
    """Only usable replies go into an HTTP cassette; a busy error would replay forever."""
    return api_error(status, body) is None


def _wait_s(r: httpx.Response, default: float) -> float:
    try:
        wait = float(r.headers.get("retry-after", default))
    except ValueError:
        wait = default
    return min(max(wait, 1.0), RETRY_AFTER_MAX_S)


async def get(
    http: httpx.AsyncClient, params: dict[str, str], api: str = API, attempts: int = 2
) -> httpx.Response:
    """GET with retries, Wikimedia's API etiquette: after HTTP 429 or 5xx, or a busy error in
    the body (honouring Retry-After), or after a network error such as a connect timeout (seen
    while recording big-o). The learning loop keeps one retry (2 attempts); background work
    such as hobby linking asks for more, backing off 2, 4, 8 s (D-079). The last failure, or
    any other API error, raises: callers degrade and log it, never a silent empty result."""
    for attempt in range(attempts):
        last = attempt == attempts - 1
        backoff = NETWORK_RETRY_S * 2**attempt
        try:
            r = await http.get(api, params=params)
        except httpx.TransportError:
            if last:
                raise
            await asyncio.sleep(backoff)
            continue
        if (r.status_code == 429 or r.status_code >= 500) and not last:
            await asyncio.sleep(max(_wait_s(r, 5.0), backoff))
            continue
        r.raise_for_status()
        code = api_error(r.status_code, r.text)
        if code in BUSY_CODES and not last:
            await asyncio.sleep(max(_wait_s(r, 5.0), backoff))
            continue
        if code is not None:
            error = WikipediaAPIError(code)
            error.retry_after = r.headers.get("retry-after", "")
            raise error
        return r
    raise AssertionError("unreachable")


def search_query(aim: str) -> str:
    """The topic of an aim, for the search box: "How binary search works" -> "binary search".
    Leaves the aim unchanged when stripping would leave too little."""
    q = " ".join(aim.split()).strip(" ?.!")
    for _ in range(2):  # "I want to understand how X works"
        q = _INTENT.sub("", q)
    q = _FILLER.sub("", q).strip(" ?.!")
    q = _TRAIL.sub("", q).strip(" ?.!")
    return q if len(q) >= 2 and q.lower() not in _STOP else aim


async def search(http: httpx.AsyncClient, query: str, limit: int = 3) -> list[str]:
    r = await get(
        http,
        {
            "action": "query",
            "list": "search",
            "srsearch": query[:300],
            "srlimit": str(limit),
            "srnamespace": "0",
            "format": "json",
            "formatversion": "2",
        },
    )
    return [str(h["title"]) for h in r.json().get("query", {}).get("search", [])][:limit]


async def extracts(http: httpx.AsyncClient, titles: list[str]) -> list[Document]:
    docs = []
    for title in titles:  # one page per request: extracts of whole pages are limited to 1
        r = await get(
            http,
            {
                "action": "query",
                "prop": "extracts",
                "explaintext": "1",
                "exsectionformat": "wiki",
                "redirects": "1",
                "titles": title,
                "format": "json",
                "formatversion": "2",
            },
        )
        for page in r.json().get("query", {}).get("pages", []):
            text = str(page.get("extract") or "")[:MAX_EXTRACT_CHARS]
            if text.strip() and not page.get("missing"):
                docs.append(to_document(str(page["title"]), text))
    return docs


_SKIP = {
    "see also",
    "references",
    "external links",
    "further reading",
    "notes",
    "bibliography",
    "sources",
}


def to_document(title: str, text: str) -> Document:
    """Split wiki-format section headings (`== H ==`) into sections; drop reference sections."""
    sections: list[Section] = []
    heading, skip = title, False
    buf: list[str] = []
    headings: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^(={2,4})\s*(.+?)\s*\1\s*$", line)
        if m:
            if buf and not skip and "".join(buf).strip():
                sections.append(Section(heading, "\n".join(buf).strip()))
            heading, buf = m.group(2), []
            skip = heading.lower() in _SKIP
            if not skip:
                headings.append(heading)
        else:
            buf.append(line)
    if buf and not skip and "".join(buf).strip():
        sections.append(Section(heading, "\n".join(buf).strip()))
    url = PAGE + title.replace(" ", "_")
    return Document(title, "wikipedia", sections, url=url, headings=headings)
