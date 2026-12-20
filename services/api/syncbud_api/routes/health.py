"""Health checks: /healthz (alive) and /readyz (dependencies reachable)."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status
from syncbud_schemas.api.Health import Health

router = APIRouter(tags=["health"])


@router.get("/healthz", response_model=Health)
async def healthz() -> Health:
    return Health.model_validate({"status": "ok", "checks": {}})


@router.get("/readyz", response_model=Health)
async def readyz(request: Request, response: Response) -> Health:
    state = request.app.state
    checks = {
        "postgres": "ok" if await state.users.ping() else "fail",
        "redis": "ok" if await _redis_ok(state.redis) else "fail",
    }
    ok = all(v == "ok" for v in checks.values())
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Health.model_validate({"status": "ok" if ok else "degraded", "checks": checks})


async def _redis_ok(redis: object) -> bool:
    try:
        return bool(await redis.ping())  # type: ignore[attr-defined]
    except Exception:
        return False
