"""Kernel runner: cluster-internal HTTP (SRS 10.2). Kernels arrive in M1."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, status

app = FastAPI(title="SyncBud kernel runner", version="0.0.0")


@app.get("/healthz")
async def healthz() -> dict[str, Any]:
    return {"status": "ok", "checks": {}}


@app.post("/run")
async def run() -> None:
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "kernels arrive in M1")
