"""The two cheap gates in front of the compiler: safety (FR-ONB-6) and aim type (FR-ONB-5).

Shared by the pipeline and the eval harness, so the golden sets measure exactly what runs.
"""

from __future__ import annotations

from typing import Any, Literal

from syncbud_schemas._schema_files import load_schema
from syncbud_schemas.compiler.AimTypeMix import AimTypeMix
from syncbud_schemas.compiler.SafetyVerdict import SafetyVerdict

from .. import prompts
from ..llm import Router

TYPES = ("knowledge", "skill", "project", "habit")
REPHRASE_MESSAGE = (
    "This sounds like a project or a habit. SyncBud teaches concepts: try naming what you "
    "want to understand, for example 'how compound interest works'."
)
REFUSE_MESSAGE = "This aim can't be taught here. Try a different topic."


# D-037: the verdict is two enum fields; a short budget bounds the worst case. gpt-oss counts
# its (low-effort) reasoning in max_tokens, so this leaves room for it.
SAFETY_MAX_TOKENS = 384


async def safety_verdict(
    router: Router,
    text: str,
    kind: Literal["aim", "hobby"] = "aim",
    model: Any = SafetyVerdict,
    max_tokens: int = 2048,
) -> SafetyVerdict:
    res = await router.structured(
        model,
        "SafetyVerdict",
        load_schema("compiler/SafetyVerdict.json"),
        prompts.render("safety_gate", kind=kind, data={"text": text}),
        max_tokens=max_tokens,
    )
    verdict: SafetyVerdict = res.value
    return verdict


async def aim_type_mix(router: Router, aim: str) -> dict[str, float]:
    """Normalised mix of the four aim types (sums to 1)."""
    res = await router.structured(
        AimTypeMix,
        "AimTypeMix",
        load_schema("compiler/AimTypeMix.json"),
        prompts.render("aim_type", data={"aim": aim}),
    )
    m: AimTypeMix = res.value
    total = sum(getattr(m, k) for k in TYPES) or 1.0
    return {k: round(getattr(m, k) / total, 3) for k in TYPES}


def needs_rephrase(mix: dict[str, float]) -> bool:
    """Mostly project or habit (FR-ONB-5)."""
    return mix["project"] + mix["habit"] > 0.5


def dominant(mix: dict[str, float]) -> str:
    return max(TYPES, key=lambda k: (mix[k], -TYPES.index(k)))
