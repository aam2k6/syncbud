"""Compile timing through the running stack (ADR-007; NFR-PERF-1 and NFR-PERF-2).

For each aim: a new guest session opens the live stream, posts the aim, and records
  * first_progress_s: POST /v1/aims -> first `syncbud.compile_progress` event (NFR-PERF-1)
  * partial_s:        POST /v1/aims -> map shown with concepts still being prepared, if ever
  * done_s:           POST /v1/aims -> terminal status (uncached path of NFR-PERF-2); a partial
                      map is not done: ADR-007 sets the limit for the full map (D-109)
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
import sys
import time
from typing import Any

import httpx

TERMINAL = {"ready", "failed", "refused", "needs_rephrase"}
GAVE_UP = "could not be prepared"  # a partial map whose background fill has ended
PROGRESS_EVERY_S = 60.0  # CLAUDE.md rule 6: a progress line with an ETA, often
STALL_S = 1800.0  # no visible change for 30 minutes: fail loudly


class StalledError(RuntimeError):
    """The compile showed no progress (status, message, concept count) for STALL_S."""


def clock() -> float:
    """Elapsed seconds. On WSL2 CLOCK_MONOTONIC was measured 8% fast against outside time, while
    CLOCK_MONOTONIC_RAW was exact (D-093), so time.monotonic() would overstate every result."""
    return time.clock_gettime(time.CLOCK_MONOTONIC_RAW)


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {msg}", file=sys.stderr, flush=True)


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


async def one(api: str, aim: str, timeout_s: float, eta_at: float) -> dict[str, Any]:
    async with httpx.AsyncClient(base_url=api, timeout=30) as http:
        token = (await http.post("/v1/sessions")).json()["token"]
        auth = {"Authorization": f"Bearer {token}"}
        ticket = (await http.post("/v1/stream-tickets", headers=auth)).json()["ticket"]
        aim_box: dict[str, str] = {}
        seen, ready = asyncio.Event(), asyncio.Event()
        listener = asyncio.create_task(first_progress(api, ticket, aim_box, seen, ready))
        await asyncio.wait_for(ready.wait(), 10)
        t0 = clock()
        r = await http.post("/v1/aims", json={"text": aim}, headers=auth)
        r.raise_for_status()
        aim_box["id"] = r.json()["aim_id"]
        first: float | None = None
        partial: float | None = None
        status = r.json()["status"]
        body: dict[str, Any] = r.json()
        last_change, last_line = t0, t0
        sig: tuple[Any, ...] = ()
        while clock() - t0 < timeout_s:
            now = clock()
            if first is None and seen.is_set():
                first = now - t0
            if status == "partial" and partial is None:
                partial = now - t0
            if status in TERMINAL or (
                status == "partial" and GAVE_UP in (body.get("message") or "")
            ):
                break
            new_sig = (status, body.get("message"), body.get("concept_count"))
            if new_sig != sig:
                sig, last_change = new_sig, now
            elif now - last_change > STALL_S:
                raise StalledError(
                    f"{aim!r}: no progress for {STALL_S / 60:.0f} min (status {status}, "
                    f"message {body.get('message')!r}); check the worker and Ollama logs"
                )
            if now - last_line >= PROGRESS_EVERY_S:
                last_line = now
                log(
                    f"{aim!r}: {now - t0:.0f}s, status {status}, {body.get('message') or ''} "
                    f"({body.get('concept_count') or 0} concepts); run ETA "
                    f"{time.strftime('%H:%M', time.localtime(max(eta_at, time.time())))}"
                )
            await asyncio.sleep(0.25 if first is None else 2)
            body = (await http.get(f"/v1/aims/{aim_box['id']}", headers=auth)).json()
            status = body["status"]
        done = clock() - t0
        listener.cancel()
        return {
            "aim": aim,
            "status": status,
            "concepts": body.get("concept_count"),
            "message": body.get("message"),  # "N of M concepts are still being prepared" if partial
            "first_progress_s": round(first, 2) if first is not None else None,
            "partial_s": round(partial, 1) if partial is not None else None,
            "done_s": round(done, 1),
        }


async def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--aim", action="append", required=True)
    ap.add_argument("--timeout", type=float, default=3600)
    ap.add_argument(
        "--expect-s", type=float, default=900, help="per-aim guess for the ETA until one finishes"
    )
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    runs: list[dict[str, Any]] = []
    for k, aim in enumerate(args.aim):
        per = sum(r["done_s"] for r in runs) / len(runs) if runs else args.expect_s
        eta_at = time.time() + per * (len(args.aim) - k)
        log(f"aim {k + 1}/{len(args.aim)}: {aim!r}")
        try:
            runs.append(await one(args.api, aim, args.timeout, eta_at))
        except StalledError as exc:
            log(f"FAILED: {exc}")
            return 1
        print(json.dumps(runs[-1]), flush=True)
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
