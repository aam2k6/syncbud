# SyncBud progress

Updated after every working step, so work can resume from here.

## Current: M0 review fixes (branch `m0-review-fixes`, PR #2)

M0 was merged as PR #1 on 2026-12-21. Review answers: docs/plans/M0.md, "Review outcome".

### Done
- FR-UI-6 reworked: plain-text rendering, per-field URL ban, `react/no-danger` lint, new schema examples and tests.
- `@vitest/coverage-v8` added, with a floor at the M0 level; THIRD_PARTY.md and VERSIONS.md updated.
- PROMPT.md and SRS milestones updated: M1 sandbox profiles + ADR, M1 coverage gate 70%, CodeBlock; design system before M2, M2 screenshots for approval, M8 polish pass.

### Waiting
- CI green on PR #2, then Akul's review and merge. M1 starts only after Akul says so.

## M0 Foundations (merged, PR #1)

Plan: [docs/plans/M0.md](docs/plans/M0.md)

### Done and verified
- Monorepo: uv workspace (Python 3.12), pnpm workspace (Node 24 via fnm).
- `packages/schemas`: 21 JSON Schemas, Pydantic + zod codegen, round-trip tests (56 py, 53 ts).
- Spikes: A2UI v1.0 processor (needs our zod gate), AG-UI 1.0 events, nsjail in a non-root read-only container.
- `services/core`: A2UI validation + AG-UI ACTIVITY_SNAPSHOT helper.
- `services/api`: guest bearer JWT, `/v1/me`, stream tickets (60 s, single use), SSE, onboarding mock categories + progress, health/ready/metrics, Alembic 0001 (users, onboarding_runs, pgvector).
- `services/worker`: ARQ ping job. `services/kernels`: nsjail argv + smoke (5/5 PASS in compose).
- `apps/web`: onboarding (5 steps, loadout bar, versus), hobby drawer, Home with live stream, A2UI adapter + `/dev/a2ui` demo. eslint, tsc, 19 vitest, `next build` pass.
- Docker images for api, worker, kernels, web. `docker-compose.yml` (CPU only) + `docker-compose.gpu.yml`. Makefile.
- ruff, mypy strict (60 files), pytest all green. `make up`: all 7 services healthy. Migration, integration test, worker ping, SSE verified.

- e2e: 9 Playwright + axe tests pass (chromium + mobile drawer), 3 runs in a row. Fixed a real mobile bug: the drawer is now portalled to <body>.

- CI workflow (native `ubuntu-24.04-arm` image builds, gitleaks, CPU-only e2e) + docs/ci.md.
- Docs: README, CLAUDE.md, THIRD_PARTY.md, schemas README, ADR-001 spike results, VERSIONS.md, docs/demos/M0.md.
- `make up-gpu` verified (Ollama on CUDA, RTX 3050); `make bench` refuses while GPU is active.

- PR #1 open (https://github.com/aam2k6/syncbud/pull/1). CI green: all 14 jobs, including CPU-only e2e and native arm64 image builds.

### Waiting
- Akul's review of PR #1. Nothing starts on M1 until approved.

### To flag in the M0 report
- @vitest/coverage-v8 needs approval for web coverage gates (M1).
- `onboarding_runs` table added in M0 to store step timings.
- ESLint 9 is deprecated, but Next's plugins don't support 10 yet.
- Starlette warns that httpx is deprecated in TestClient ("httpx2").
- nsjail needs seccomp/AppArmor unconfined; custom profile planned for M1.
- Plain-text schema fields forbid `<`, `>` and `://`.
- Redis has no host port (6379 was taken on the dev machine); host ports are configurable in `.env`.
