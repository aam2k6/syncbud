from __future__ import annotations

import pytest
from syncbud_core.a2ui import builders
from syncbud_kernels import math_kernel


@pytest.mark.parametrize("family", sorted(math_kernel.FAMILIES))
@pytest.mark.parametrize("seed", range(8))
def test_FR_UI_3_every_math_item_renders_valid_a2ui(family: str, seed: int) -> None:
    for surface in range(3):
        it = math_kernel.generate(family, seed, surface).as_dict()
        msgs = builders.scenario(
            "item_x",
            "i1",
            "Question 1",
            it["prompt"],
            {"kind": it["answer_kind"], "placeholder": "x"},
            judged=False,
            tex=it["tex"],
        )
        assert msgs[1]["updateComponents"]["components"][0]["component"] == "ScenarioCard"


def test_FR_UI_6_text_is_scrubbed_of_urls() -> None:
    msgs = builders.scenario(
        "s",
        "i",
        "T",
        "see https://evil.example now",
        {"kind": "text", "placeholder": "p"},
        judged=True,
        code="url = 'http://x'\n",
        tex="\\href{https://x}{y}",
        trace={
            "code": "a = 1",
            "steps": [{"line": 1, "event": "line", "vars": [{"name": "u", "value": "http://x"}]}],
        },
        feedback={"correct": False, "message": "see ftp://x", "expected": "file://y"},
    )
    comps = {c["id"]: c for c in msgs[1]["updateComponents"]["components"]}
    assert "://" not in str(comps)
    assert "math" not in comps  # a formula with a URL is dropped, never cut
    assert comps["root"]["media"] == ["code", "trace"]


def test_concept_graph_ids_are_safe() -> None:
    msgs = builders.concept_graph(
        "map_1", "Map", [("c0", "A", "available"), ("9x", "B", "locked")], [("c0", "9x")], "9x"
    )
    graph = msgs[1]["updateComponents"]["components"][0]
    assert [n["id"] for n in graph["nodes"]] == ["c0", "n9x"] and graph["selected"] == "n9x"
