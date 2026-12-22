# SyncBud

SyncBud teaches any concept through the hobbies you love. Requirements are in
[docs/SRS.md](docs/SRS.md) (source of truth) and the build runbook is [PROMPT.md](PROMPT.md).
Current status: [PROGRESS.md](PROGRESS.md).

> **M1 (aim compiler and plain loop).** Type an aim (optionally add notes): SyncBud grounds it
> in your notes and Wikipedia, compiles a checked concept map with a small local model, and
> teaches each concept with Transfer items that the math and code kernels check exactly
> (rubric items are marked "judged, not proven"). Hobby suggestions, versus scores and the
> onboarding preview are still **mock data** until M2; hobby skins arrive in M3/M4.

## Quick start (WSL2 Ubuntu)

Prerequisites: Docker Engine inside Ubuntu, Node 24 via fnm (`fnm use`), pnpm via
`corepack enable`, and uv. Details: [docs/plans/M0.md](docs/plans/M0.md), section 2.

```bash
uv sync --all-packages     # Python workspace (all members)
pnpm install               # JS workspace
make up                    # full stack, CPU only; creates .env from .env.example
make model                 # pull the local model into Ollama (once, ~2.5 GB)
open http://localhost:3000 # or paste into a browser
```

| Service | URL (host) | |
|---|---|---|
| web | http://localhost:3000 | Next.js |
| api | http://localhost:8000 | FastAPI; `/healthz`, `/readyz`, `/metrics` |
| postgres | localhost:5432 | pgvector, user/db `syncbud` |
| ollama | localhost:11434 | local model (ADR-002); `make model` pulls it |
| redis, worker, worker-retrieval, kernels | internal only | two worker roles (D-010) |

A compile runs CPU-only by default and takes minutes; the aim page streams its progress
(ADR-007).

Host ports are set in `.env` if something else uses them.

## Commands

```
make up / up-lite / down / logs     stack (up-lite skips Ollama)
make model                          pull the configured local model
make up-gpu                         LOCAL ONLY: GPU for Ollama + worker (ADR-005)
make up-e2e                         stack replaying recorded model/Wikipedia replies (CI e2e)
make codegen                        after editing packages/schemas/json
make lint typecheck test            all static checks and unit tests
make test-integration               Python tests against the running Postgres
make test-e2e                       Playwright + axe against the running stack (in Docker)
make kernels-smoke                  nsjail limits inside the kernels container
make eval-smoke                     DRAFT golden sets from recorded cassettes (CI)
make eval / eval-record             golden sets against the live local model / re-record
make eval-hosted                    golden aims with the free hosted tier first (keys in .env; ADR-002)
make seed-aims                      pre-compile the common aims into the shared cache (ADR-009)
```

`make replay bench load seed prewarm` are stubs for later milestones and fail on purpose. `bench` and `load` refuse to run while the GPU override is active: latency
targets are measured CPU-only.

## Layout

```
apps/web               Next.js app (onboarding, hobby drawer, home, A2UI adapter)
packages/schemas       JSON Schema source of truth + generated Pydantic and zod
services/core          shared Python: LLM router, retrieval, aim compiler, learning loop, A2UI
services/api           FastAPI (sessions, SSE, onboarding, uploads, aims, concepts, actions)
services/worker        ARQ workers: compile role and retrieval role
services/kernels       math and code kernels; nsjail sandbox (seccomp profile, ADR-006)
evals/                 DRAFT golden sets, harness, cassettes, reports
infra/                 OpenTofu (OCI), cloud-init, k8s (Kustomize), security profiles
docker/                Dockerfiles; docker-compose*.yml at the root
docs/                  SRS, ADRs, decisions, plans, CI notes, versions, demos
```

## License

All dependencies are free / OSI-licensed: [THIRD_PARTY.md](THIRD_PARTY.md).
