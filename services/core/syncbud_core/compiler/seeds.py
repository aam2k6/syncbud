"""Aim seeds (ADR-009): common aims pre-compiled into the shared aim-graph cache.

The seed file is data we wrote; it is still validated (ids, lengths, no URLs). Each seed's
graph is stored under the seed text and every alias, so near phrasings hit the cache.
Provenance records which tier compiled it, so a later run with a hosted key can upgrade a
locally compiled seed, and a prompt change recompiles it.
"""

from __future__ import annotations

import dataclasses
import pathlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from ..llm.router import Router, StructuredResult
from ..prompts import VERSIONS
from .families import RULES

SYSTEM_USER_ID = "00000000-0000-4000-8000-00000000a1e5"  # migration 0004; kind = 'system'
TIER_RANK = {"local": 0, "mixed": 1, "hosted": 2}
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class SeedFileError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class AimSeed:
    id: str
    aim: str
    domain: str
    aliases: tuple[str, ...] = ()

    @property
    def phrasings(self) -> tuple[str, ...]:
        seen: dict[str, None] = {self.aim: None}
        for a in self.aliases:
            seen.setdefault(a, None)
        return tuple(seen)


def parse_seeds(doc: Any) -> list[AimSeed]:
    if not isinstance(doc, dict) or not isinstance(doc.get("seeds"), list):
        raise SeedFileError("expected a mapping with a 'seeds' list")
    out: list[AimSeed] = []
    ids: set[str] = set()
    for i, row in enumerate(doc["seeds"]):
        if not isinstance(row, dict):
            raise SeedFileError(f"seed {i}: not a mapping")
        sid, aim = str(row.get("id", "")), str(row.get("aim", "")).strip()
        aliases = row.get("aliases") or []
        if not _ID.match(sid) or sid in ids:
            raise SeedFileError(f"seed {i}: bad or duplicate id {sid!r}")
        if not isinstance(aliases, list):
            raise SeedFileError(f"{sid}: aliases must be a list")
        texts = [aim, *(str(a).strip() for a in aliases)]
        for n, t in enumerate(texts):
            low = 3 if n == 0 else 2  # an alias is only a cache key ("what is pH" -> "ph")
            if not low <= len(t) <= 200 or "://" in t:
                raise SeedFileError(f"{sid}: text must be {low}-200 characters without URLs: {t!r}")
        ids.add(sid)
        out.append(AimSeed(sid, aim, str(row.get("domain", "")), tuple(texts[1:])))
    return out


def load_seeds(path: str | pathlib.Path) -> list[AimSeed]:
    import yaml  # PyYAML; only the seeding job imports it

    return parse_seeds(yaml.safe_load(pathlib.Path(path).read_text(encoding="utf-8")))


class RecordingRouter(Router):
    """A Router that remembers which provider answered each call (seed provenance)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.providers: list[str] = []

    async def structured(self, *args: Any, **kwargs: Any) -> StructuredResult[Any]:
        res = await super().structured(*args, **kwargs)
        self.providers.append(res.provider)
        return res


def tier(providers: Sequence[str]) -> str:
    """'hosted' if every call was answered by a hosted provider, 'local' if none was."""
    hosted = [p != "local" for p in providers]
    if hosted and all(hosted):
        return "hosted"
    return "mixed" if any(hosted) else "local"


def local_only(router: Router) -> RecordingRouter:
    cfg = dataclasses.replace(router.config, hosted=())
    return RecordingRouter(cfg, router.transport, router.usage)


def recording(router: Router) -> RecordingRouter:
    return RecordingRouter(router.config, router.transport, router.usage)


def provenance(seed: AimSeed, providers: Sequence[str], router: Router) -> dict[str, Any]:
    return {
        "tier": tier(providers),
        "providers": sorted(set(providers)),
        "local_model": router.config.local.model,
        "prompts": dict(VERSIONS),
        "rules": RULES,
        "phrasings": list(seed.phrasings),
        "compiled_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def needs_compile(seed: AimSeed, prov: dict[str, Any] | None, available: str) -> str | None:
    """Why the seed should be (re)compiled now, or None to keep the cached graph."""
    if prov is None:
        return "missing"
    if prov.get("prompts") != dict(VERSIONS):
        return "prompts changed"
    if prov.get("rules") != RULES:
        return "rules changed"
    if prov.get("phrasings") != list(seed.phrasings):
        return "seed text changed"
    if TIER_RANK.get(available, 0) > TIER_RANK.get(str(prov.get("tier")), 0):
        return f"upgrade {prov.get('tier')} -> {available}"
    return None


async def hosted_has_room(router: Router, share: float, now: float | None = None) -> bool:
    """True when some hosted provider has used less than `share` of its daily free limit,
    so seeding leaves the rest of the quota to learners."""
    from ..llm.usage import window_key

    for p in router.config.hosted:
        if p.rpd is None:
            return True
        key, _ = window_key(p.name, "day", now)
        if await router.usage.get(key) < int(p.rpd * share):
            return True
    return False
