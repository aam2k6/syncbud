"""FR-INT-9: generic archetype schemas for hobbies with thin sources.

Each archetype is the cited lean extraction (FR-INT-3) of its own Wikipedia article, so the
fallback keeps the rule that every element is cited. They are built once with
`uv run python -m syncbud_core.profiler.archetypes --build` (local model, about a minute each
on CPU) and committed as data; the learner is then invited to describe the hobby in one line,
which becomes a schema patch (FR-INT-7).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
import uuid
from functools import cache
from pathlib import Path
from typing import Any

from syncbud_schemas.HobbySchema import HobbySchema

DATA = Path(__file__).parent / "data" / "archetypes.json"
ARTICLES = {
    "sport": "Sport",
    "story": "Narrative",
    "music": "Music",
    "game": "Game",
    "craft": "Handicraft",
    "collection": "Collecting",
}
BY_CATEGORY = {
    "sports": "sport",
    "fitness_outdoors": "sport",
    "tv_film": "story",
    "anime_manga": "story",
    "books_stories": "story",
    "music": "music",
    "games": "game",
    "cooking_food": "craft",
    "art_craft": "craft",
    "tech_making": "craft",
    "science_nature": "collection",
    "something_else": "game",  # rules, goals and players map onto the widest range of aims
}
INVITE = "We couldn't find much about {label}. Describe it in one line so we can use it."
_NS = uuid.UUID("0b8f7a2e-3c1d-4e5f-9a6b-7c8d9e0f1a2b")


def archetype_node_id(name: str) -> uuid.UUID:
    return uuid.uuid5(_NS, f"archetype:{name}")


@cache
def _all() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = json.loads(DATA.read_text(encoding="utf-8"))
    return data


def archetype(name: str) -> HobbySchema:
    return HobbySchema.model_validate(_all()[name])


def for_category(category: str) -> tuple[str, HobbySchema]:
    name = BY_CATEGORY.get(category, "game")
    return name, archetype(name)


async def build() -> dict[str, Any]:
    """Rebuild the archetype file from Wikipedia and the local model (no hosted calls)."""
    from ..llm import Router
    from ..llm.config import from_env
    from ..llm.transport import LiteLLMTransport
    from ..retrieval.wikipedia import client, extracts
    from .extraction import extract

    cfg = from_env(
        {
            "SYNCBUD_LLM_HOSTED": "none",
            "OLLAMA_URL": os.environ.get("OLLAMA_URL", "http://localhost:11434"),
            "SYNCBUD_LLM_LOCAL_TIMEOUT_S": "300",
        }
    )
    router = Router(cfg, LiteLLMTransport(cfg.api_base))
    result: dict[str, Any] = {}
    start = time.monotonic()
    async with client() as http:
        for i, (name, title) in enumerate(ARTICLES.items(), 1):
            (doc,) = await extracts(http, [title])
            schema = await extract(router, archetype_node_id(name), title, 1, doc, lean=True)
            result[name] = schema.model_dump(mode="json")
            done = time.monotonic() - start
            eta = done / i * (len(ARTICLES) - i)
            print(
                f"[{i}/{len(ARTICLES)}] {name}: {len(schema.elements)} cited elements; "
                f"{done:.0f}s so far, ETA {eta:.0f}s",
                flush=True,
            )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--build", action="store_true")
    if p.parse_args().build:
        built = asyncio.run(build())
        DATA.write_text(json.dumps(built, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
