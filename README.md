# SyncBud

SyncBud teaches any concept through the hobbies you love. Requirements are in
[docs/SRS.md](docs/SRS.md) (source of truth) and the build runbook is [PROMPT.md](PROMPT.md).
Current status: [PROGRESS.md](PROGRESS.md).

> **M0 (foundations).** The web screens are shells. Hobby suggestions, versus scores and
> the preview use **mock data**, labelled in code. Real resolution, mappings and teaching
> arrive from M1 onwards.

## Quick start (WSL2 Ubuntu)

Prerequisites: Docker Engine inside Ubuntu, Node 24 via fnm (`fnm use`), pnpm via
`corepack enable`, and uv. Details: [docs/plans/M0.md](docs/plans/M0.md), section 2.

```bash
uv sync --all-packages     # Python workspace (all members)
pnpm install               # JS workspace
make up                    # full stack, CPU only; creates .env from .env.example
open http://localhost:3000 # or paste into a browser
```

| Service | URL (host) | |
|---|---|---|
| web | http://localhost:3000 | Next.js |
| api | http://localhost:8000 | FastAPI; `/healthz`, `/readyz`, `/metrics` |
| postgres | localhost:5432 | pgvector, user/db `syncbud` |
| ollama | localhost:11434 | no model pulled in M0 |
| redis, worker, kernels | internal only | |

Host ports are set in `.env` if something else uses them.

## Commands

```
make up / up-lite / down / logs     stack (up-lite skips Ollama)
make up-gpu                         LOCAL ONLY: GPU for Ollama + worker (ADR-005)
make codegen                        after editing packages/schemas/json
make lint typecheck test            all static checks and unit tests
make test-integration               Python tests against the running Postgres
make test-e2e                       Playwright + axe against the running stack (in Docker)
make kernels-smoke                  nsjail limits inside the kernels container
```

`make eval-smoke eval replay bench load seed prewarm` are stubs for later milestones and
fail on purpose. `bench` and `load` refuse to run while the GPU override is active: latency
targets are measured CPU-only.

## Layout

```
apps/web               Next.js app (onboarding, hobby drawer, home, A2UI adapter)
packages/schemas       JSON Schema source of truth + generated Pydantic and zod
services/core          shared Python (A2UI validation, AG-UI events)
services/api           FastAPI (guest sessions, SSE stream, onboarding)
services/worker        ARQ worker
services/kernels       nsjail sandbox for verification kernels
docker/                Dockerfiles; docker-compose*.yml at the root
docs/                  SRS, ADRs, plans, CI notes, versions, demos
```

## License

All dependencies are free / OSI-licensed: [THIRD_PARTY.md](THIRD_PARTY.md).
