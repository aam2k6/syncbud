"""Schema round-trip tests (SRS 9.2, M0 acceptance).

Every valid example must pass JSON Schema validation, parse with the generated
Pydantic model and dump back to identical JSON. Every invalid example must be
rejected by JSON Schema and by Pydantic (except the documented codegen gaps).
The zod side is covered by tests/roundtrip.test.ts over the same files.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import BaseModel, ValidationError
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
JSON_DIR = ROOT / "json"
EXAMPLES = ROOT / "examples"

# Constraints datamodel-code-generator cannot express in Pydantic. Each gap must be
# enforced elsewhere and listed here so the list cannot grow silently.
PYDANTIC_GAPS: set[str] = set()


def _schemas() -> dict[str, dict[str, Any]]:
    return {
        str(p.relative_to(JSON_DIR).with_suffix("")): json.loads(p.read_text())
        for p in sorted(JSON_DIR.rglob("*.json"))
    }


SCHEMAS = _schemas()
REGISTRY: Registry[Any] = Registry().with_resources(
    (s["$id"], Resource.from_contents(s)) for s in SCHEMAS.values()
)


def _validator(schema_key: str) -> Draft202012Validator:
    return Draft202012Validator(
        SCHEMAS[schema_key], registry=REGISTRY, format_checker=FormatChecker()
    )


def _model(schema_key: str) -> type[BaseModel]:
    module = importlib.import_module("syncbud_schemas." + schema_key.replace("/", "."))
    model = getattr(module, SCHEMAS[schema_key]["title"])
    assert isinstance(model, type) and issubclass(model, BaseModel)
    return model


def _examples(kind: str) -> list[tuple[str, str, Path]]:
    out = []
    for p in sorted((EXAMPLES / kind).rglob("*.json")):
        key = str(p.parent.relative_to(EXAMPLES / kind))
        out.append((key, str(p.relative_to(EXAMPLES / kind)), p))
    return out


def test_every_schema_has_a_valid_example() -> None:
    covered = {key for key, _, _ in _examples("valid")}
    assert covered == set(SCHEMAS), f"schemas without examples: {set(SCHEMAS) - covered}"


def test_every_schema_is_valid_2020_12() -> None:
    for key, schema in SCHEMAS.items():
        Draft202012Validator.check_schema(schema)
        assert schema["$id"].endswith(key + ".json"), key
        assert schema.get("title"), key


@pytest.mark.parametrize(("key", "name", "path"), _examples("valid"), ids=lambda v: str(v))
def test_valid_example_roundtrips(key: str, name: str, path: Path) -> None:
    data = json.loads(path.read_text())
    _validator(key).validate(data)
    model = _model(key).model_validate(data)
    dumped = model.model_dump(mode="json", by_alias=True, exclude_unset=True)
    assert dumped == data
    # And once more through JSON text, as the API sends it.
    again = _model(key).model_validate_json(
        model.model_dump_json(by_alias=True, exclude_unset=True)
    )
    assert again == model


@pytest.mark.parametrize(("key", "name", "path"), _examples("invalid"), ids=lambda v: str(v))
def test_invalid_example_is_rejected(key: str, name: str, path: Path) -> None:
    data = json.loads(path.read_text())
    errors = list(_validator(key).iter_errors(data))
    assert errors, f"JSON Schema accepted invalid example {name}"
    if name in PYDANTIC_GAPS:
        return
    with pytest.raises(ValidationError):
        _model(key).model_validate(data)


def test_FR_UI_6_component_text_rejects_urls() -> None:
    v = _validator("components/FallbackCard")
    base = {"id": "x", "component": "FallbackCard"}
    for bad in ["go to https://evil.example", "javascript://x", "ftp://host/file"]:
        assert list(v.iter_errors({**base, "message": bad})), bad


def test_FR_UI_6_component_text_allows_math_and_code() -> None:
    # Spec text is rendered as plain, escaped text, so markup-looking characters are safe
    # and needed for maths and code (Akul, M0 review point 6).
    v = _validator("components/FallbackCard")
    base = {"id": "x", "component": "FallbackCard"}
    for ok in [
        "a < b",
        "if x > y",
        "f: A -> B",
        "x <= y && y >= z",
        "<b>shown literally</b>",
        "Time: 10:30",
        "ends with colon:",
    ]:
        v.validate({**base, "message": ok})


def test_FR_UI_7_text_blocks_at_most_280_chars() -> None:
    v = _validator("components/FallbackCard")
    v.validate({"id": "x", "component": "FallbackCard", "message": "a" * 280})
    assert list(v.iter_errors({"id": "x", "component": "FallbackCard", "message": "a" * 281}))
