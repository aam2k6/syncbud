"""Compile timing through the running stack (ADR-007; NFR-PERF-1 and NFR-PERF-2).

For each aim: a new guest session opens the live stream, posts the aim, and records
  * first_progress_s: POST /v1/aims -> first `syncbud.compile_progress` event (NFR-PERF-1)
  * done_s:           POST /v1/aims -> terminal status (uncached path of NFR-PERF-2)
Run it CPU-only (`make down && make up`, never `up-gpu`): NFR latency is measured on CPU.

    uv run python -m evals.compile_timing --api http://localhost:8000 \
        --aim "How binary search works" --out evals/reports/adr007-cpu.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import platform
import time
from typing import Any

import httpx

TERMINAL = {"ready", "failed", "refused", "needs_rephrase"}


async def first_progress(
    api: str, ticket: str, aim_box: dict[str, str], seen: asyncio.Event, ready: asyncio.Event
) -> None:
    async with (
        httpx.AsyncClient(timeout=httpx.Timeout(10.0, read=7200.0)) as http,
        http.stream("GET", f"{api}/v1/stream", params={"ticket": ticket}) as resp,
    ):
        async for line in resp.aiter_lines():
            if not line.startswith("data:"):
                continue
            ev = json.loads(line[5:])
            if ev.get("name") == "syncbud.stream_ready":
                ready.set()
            elif ev.get("name") == "syncbud.compile_progress" and ev.get("value", {}).get(
                "aim_id"
            ) == aim_box.get("id"):
                seen.set()
                return


async def one(api: str, aim: str, timeout_s: float) -> dict[str, Any]:
    async with httpx.AsyncClient(base_url=api, timeout=30) as http:
        token = (await http.post("/v1/sessions")).json()["token"]
        auth = {"Authorization": f"Bearer {token}"}
        ticket = (await http.post("/v1/stream-tickets", headers=auth)).json()["ticket"]
        aim_box: dict[str, str] = {}
        seen, ready = asyncio.Event(), asyncio.Event()
        listener = asyncio.create_task(first_progress(api, ticket, aim_box, seen, ready))
        await asyncio.wait_for(ready.wait(), 10)
        t0 = time.monotonic()
        r = await http.post("/v1/aims", json={"text": aim}, headers=auth)
        r.raise_for_status()
        aim_box["id"] = r.json()["aim_id"]
        first: float | None = None
        status = r.json()["status"]
        body: dict[str, Any] = r.json()
        while time.monotonic() - t0 < timeout_s:
            if first is None and seen.is_set():
                first = time.monotonic() - t0
            if status in TERMINAL:
                break
            await asyncio.sleep(0.25 if first is None else 2)
            body = (await http.get(f"/v1/aims/{aim_box['id']}", headers=auth)).json()
            status = body["status"]
        done = time.monotonic() - t0
        listener.cancel()
        return {
            "aim": aim,
            "status": status,
            "concepts": body.get("concept_count"),
            "first_progress_s": round(first, 2) if first is not None else None,
            "done_s": round(done, 1),
        }


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--aim", action="append", required=True)
    ap.add_argument("--timeout", type=float, default=3600)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    runs = []
    for aim in args.aim:
        runs.append(await one(args.api, aim, args.timeout))
        print(json.dumps(runs[-1]))
    report = {
        "machine": {"cpu": platform.processor() or platform.machine(), "note": "CPU-only stack"},
        "runs": runs,
    }
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(out.write_text, json.dumps(report, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
