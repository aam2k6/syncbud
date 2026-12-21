# CI

Workflow: [`.github/workflows/ci.yml`](../.github/workflows/ci.yml). It runs on every pull
request and on pushes to `main`. All third-party actions are pinned to a commit SHA, with the
release tag in a comment.

| Job | What it checks |
|---|---|
| `python` | `uv sync --locked --all-packages`, ruff lint + format, mypy strict, pytest with coverage |
| `web` | `pnpm install --frozen-lockfile`, eslint, tsc, vitest (schemas + web) |
| `codegen-fresh` | `make codegen` produces no diff, so Pydantic and zod match the JSON Schemas |
| `compose-config` | `docker-compose.yml` and the GPU override both validate |
| `gitleaks` | full git history, default rules plus the narrow allowlist in `.gitleaks.toml` |
| `e2e` | `make up-lite` (CPU only, no Ollama), Postgres integration test, nsjail smoke, Playwright + axe |
| `images` | builds api, worker, kernels and web for `linux/amd64` and `linux/arm64` (no push) |

## arm64 builds use native ARM runners

Production is an OCI Ampere (arm64) VM, so every image is built for arm64 as well as amd64.
CI builds arm64 on GitHub's **native** `ubuntu-24.04-arm` hosted runners, not with QEMU
emulation. These runners are generally available and free for public repositories, which
SyncBud is. Each architecture is a separate matrix job on its own runner type, so builds are
fast and run real arm64 code (for example the nsjail compile in the kernels image).

If the repository ever becomes private, arm64 hosted runners are billed. Then either accept
the cost, or switch the arm64 jobs to `ubuntu-24.04` with `docker/setup-qemu-action` (slower).

M0 builds without pushing. Publishing to GHCR (multi-arch manifest, signed) arrives with the
deploy work in M7.

## CPU only

CI has no GPU. The GPU override (`docker-compose.gpu.yml`, ADR-005) is only checked for valid
config, never started. Latency targets (NFRs) are measured on CPU-only runs.

## The nsjail step

Ubuntu 24.04 restricts unprivileged user namespaces for unconfined processes
(`kernel.apparmor_restrict_unprivileged_userns=1`), and nsjail needs them. The `e2e` job
turns this off on the throwaway CI VM only. M1 replaces the kernels container's
`seccomp=unconfined` / `apparmor=unconfined` with dedicated profiles, and the production host
setup is decided then.
