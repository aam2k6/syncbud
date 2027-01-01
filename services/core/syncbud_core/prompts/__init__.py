"""Versioned prompts (SRS 10.x, NFR-SEC-3).

Each prompt is a file `<name>.v<N>.txt` with a `### system` and a `### user` part. Variables are
`{{name}}`. Values passed through `data=` are untrusted (learner or retrieved text): they are
wrapped in `<data name="...">` blocks, and any closing tag inside them is neutralised, so they
cannot end the block and pose as instructions. Bump the version to change a prompt; the
cassette key changes with the text, so recordings never go silently stale.
"""

from __future__ import annotations

import re
from functools import cache
from importlib.resources import files

VERSIONS: dict[str, int] = {
    "safety_gate": 2,
    "aim_type": 1,
    "skeleton": 1,
    "concept_details": 1,
    "concept_details_local": 2,
    "code_draft": 1,
    "rubric_items": 1,
    "rubric_items_long": 1,
    "rubric_items_batch": 1,
    "quiz_review": 1,
    "coverage": 1,
    "hobby_link": 4,
    "hobby_extract": 1,
    "recover": 1,
}
_VAR = re.compile(r"\{\{([a-z_]+)\}\}")
_CLOSE = re.compile(r"</\s*data", re.IGNORECASE)


class PromptError(KeyError):
    pass


@cache
def _load(name: str, version: int) -> tuple[str, str]:
    text = files(__package__).joinpath(f"{name}.v{version}.txt").read_text()
    _, rest = text.split("### system\n", 1)
    system, user = rest.split("### user\n", 1)
    return system.strip(), user.strip()


def wrap(name: str, value: str) -> str:
    safe = _CLOSE.sub("</ data", value)
    return f'<data name="{name}">\n{safe}\n</data>'


def render(
    name: str, *, data: dict[str, str] | None = None, **params: str | int
) -> list[dict[str, str]]:
    """Return chat messages. `params` are trusted (ours); `data` values are untrusted."""
    if name not in VERSIONS:
        raise PromptError(name)
    system, user = _load(name, VERSIONS[name])
    values: dict[str, str] = {k: str(v) for k, v in params.items()}
    values.update({k: wrap(k, v) for k, v in (data or {}).items()})
    missing = set(_VAR.findall(system + user)) - set(values)
    if missing:
        raise PromptError(f"{name}: missing {sorted(missing)}")
    sub = lambda m: values[m.group(1)]  # noqa: E731
    return [
        {"role": "system", "content": _VAR.sub(sub, system)},
        {"role": "user", "content": _VAR.sub(sub, user)},
    ]


def variables(name: str) -> set[str]:
    system, user = _load(name, VERSIONS[name])
    return set(_VAR.findall(system + user))
