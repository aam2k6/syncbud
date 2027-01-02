"""Kernel runner: cluster-internal HTTP (SRS 10.2). `POST /run` with kernel, op and payload.

It is never exposed outside the cluster (compose: no published port; k8s: NetworkPolicy).
Payloads are validated with the generated schemas; untrusted code runs only in nsjail.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from syncbud_schemas.kernels.CodeSpec import CodeSpec
from syncbud_schemas.kernels.KernelItem import KernelItem
from syncbud_schemas.kernels.KernelVerdict import KernelVerdict

from . import code_kernel, code_walks, math_kernel, walks
from .answers import AnswerError
from .code_kernel import KernelError, NsjailRunner, Runner


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kernel: Literal["math", "code"]
    op: Literal["generate", "check", "solve", "differential", "trace", "walk", "check_step"]
    payload: dict[str, Any] = Field(default_factory=dict)


def create_app(runner: Runner | None = None) -> FastAPI:
    app = FastAPI(title="SyncBud kernel runner", version="0.1.0")
    app.state.runner = runner or NsjailRunner()

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {"status": "ok", "checks": {}}

    @app.get("/families")
    async def families() -> dict[str, list[str]]:
        return {"math": sorted(math_kernel.FAMILIES)}

    @app.post("/run")
    async def run(req: RunRequest, request: Request) -> dict[str, Any]:
        r: Runner = request.app.state.runner
        try:
            return await _dispatch(r, req)
        except AnswerError as exc:  # not a wrong answer: the learner is asked again (D-103)
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)[:280]) from exc
        except (KeyError, ValueError, TypeError) as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"bad payload: {type(exc).__name__}"
            ) from exc
        except KernelError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)[:300]) from exc

    return app


async def _dispatch(r: Runner, req: RunRequest) -> dict[str, Any]:
    p = req.payload
    if req.op == "check_step":  # a prediction inside a worked example (D-130)
        right = (walks if req.kernel == "math" else code_walks).check(p["step"], str(p["answer"]))
        return {"correct": right}
    if req.kernel == "math":
        if req.op == "walk":
            return walks.walk(p["family"], int(p.get("seed", 0)), list(p.get("asked", [])))
        if req.op == "generate":
            item = math_kernel.generate(
                p["family"], int(p.get("seed", 0)), int(p.get("surface", 0))
            ).as_dict()
            return KernelItem.model_validate(item).model_dump(mode="json")
        if req.op == "solve":
            return {
                "expected": str(
                    math_kernel.solve(KernelItem.model_validate(p["item"]).model_dump())
                )
            }
        if req.op == "check":
            item = KernelItem.model_validate(p["item"]).model_dump()
            return KernelVerdict.model_validate(
                math_kernel.check(item, str(p["answer"]))
            ).model_dump()
        raise ValueError(req.op)
    # code kernel
    if req.op == "walk":
        spec = CodeSpec.model_validate(p["spec"]).model_dump()
        seen = [list(a) for a in p.get("asked", [])]
        keep = [list(a) for a in p.get("questions", [])]
        return await code_walks.walk(r, spec, int(p.get("seed", 0)), seen, keep)
    if req.op == "generate":
        spec = CodeSpec.model_validate(p["spec"]).model_dump()
        asked = [list(a) for a in p.get("asked", [])]
        item = await code_kernel.generate(
            r, spec, int(p.get("seed", 0)), int(p.get("surface", 0)), asked
        )
        return KernelItem.model_validate(item).model_dump(mode="json")
    if req.op == "check":
        item = KernelItem.model_validate(p["item"]).model_dump()
        return KernelVerdict.model_validate(
            await code_kernel.check(r, item, str(p["answer"]))
        ).model_dump()
    if req.op == "solve":
        item = KernelItem.model_validate(p["item"]).model_dump()
        return {"expected": await code_kernel.solve(r, item)}
    if req.op == "differential":
        return await code_kernel.differential(
            r,
            str(p["code_a"]),
            str(p["code_b"]),
            str(p["function"]),
            str(p["signature"]),
            list(p["cases"]),
            [str(c) for c in p.get("checks", [])],
        )
    if req.op == "trace":
        out = await code_kernel.execute(
            r, str(p["code"]), str(p["function"]), [list(p["args"])], trace=True
        )
        return {"trace": out["trace"], "result": out["results"][0]}
    raise ValueError(req.op)


def app() -> FastAPI:  # uvicorn --factory
    return create_app()
