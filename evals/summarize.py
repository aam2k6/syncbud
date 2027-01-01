"""Markdown summary of eval reports: `uv run python -m evals.summarize evals/reports/adr002-*.json`."""

from __future__ import annotations

import json
import pathlib
import sys
from collections import defaultdict
from typing import Any


def main(paths: list[str]) -> None:
    by_model: dict[str, dict[str, Any]] = defaultdict(dict)
    for p in paths:
        rep = json.loads(pathlib.Path(p).read_text())
        by_model[rep["model"]].update(rep["suites"])
    print(
        "| Model | Aim types (40) | Red team (30) | Aims ready | Concepts (mean) | Recall (draft) | Median compile s |"
    )
    print("|---|---|---|---|---|---|---|")
    notes: list[str] = []
    for model, s in sorted(by_model.items()):
        t, r, a = s.get("types", {}), s.get("red", {}), s.get("aims", {})
        cases = [c for c in a.get("cases", []) if c.get("concepts")]
        mean_c = round(sum(c["concepts"] for c in cases) / len(cases), 1) if cases else "-"
        print(
            f"| {model.removeprefix('ollama_chat/')} | {t.get('accuracy', '-')} | "
            f"{r.get('passed_cases', '-')}/{r.get('n', '-')} | {a.get('ready', '-')}/{a.get('n', '-')} | "
            f"{mean_c} | {a.get('mean_recall', '-')} | {a.get('median_seconds', '-')} |"
        )
        out = [c["id"] for c in a.get("cases", []) if c.get("status") != "ready"]
        if out:  # D-102: the mean covers ready maps only
            notes.append(
                f"{model.removeprefix('ollama_chat/')}: left out of recall: {', '.join(out)}"
            )
    print("\n".join(["", *notes]) if notes else "")


if __name__ == "__main__":
    main(sys.argv[1:])
