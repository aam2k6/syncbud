# Pinned versions

The runbook (PROMPT.md 1.2) requires checking fast-moving APIs against their official sources before use and recording the pinned version here. "Checked" is the date the registry or docs were read. A version becomes "pinned" when it goes into a lockfile.

## Checked on 2026-12-20, before M0

### A2UI (generative UI protocol)

| Item | Finding | Source |
| --- | --- | --- |
| Current spec | **v1.0, status "Current"**, last updated 2026-12-15. v0.9 and v0.9.1 are previous versions. | a2ui.org/specification/v1.0-a2ui |
| Repository | Moved from `google/A2UI` to `a2ui-project/a2ui` (the old URL redirects). | GitHub |
| v1.0 vs v0.9 | Wire envelopes renamed to `agent_to_renderer` / `renderer_to_agent`; bindings use `@path` / `@call`; component envelope keys take `@` (`@catalogId`, `@accessibility`, `@metadata`, `@checks`); new function RPC messages; `createSurface` can carry the first component tree and data model; **`theme` removed from `createSurface`** (styling is left to the host app). Message types still include `createSurface`, `updateComponents`, `updateDataModel`, `deleteSurface`. | v1.0 spec, "Changes from previous versions" |
| React renderer | `@a2ui/react` **0.17.1** (2026-12-12, Apache-2.0), with `@a2ui/web_core` **0.18.0**. Renders v0.9, v0.9.1 and v1.0 surfaces; custom catalogs supported; peer deps React 17–19 and zod ^3.25. Still 0.x: minor releases roughly every 2–3 weeks. | npm registry, package README |
| Python | `a2ui-core` **0.9.0** (protocol messages, validation), `a2ui-agent-sdk` **0.14.1**. | PyPI |
| Transport | The spec names AG-UI as the standard transport binding. | v1.0 spec, "Transport bindings" |

**Decision (2026-12-20):** pin A2UI **v1.0** with `@a2ui/react`. FR-UI-1 and FR-UI-2 are updated; see ADR-001. Exact package versions are pinned when the web app is created in M0.

### AG-UI (agent–user interaction protocol)

| Item | Finding | Source |
| --- | --- | --- |
| Protocol / SDKs | `@ag-ui/core`, `@ag-ui/client`, `@ag-ui/encoder` **1.0.5** (2026-11-17, MIT). Python `ag-ui-protocol` **1.0.0** (2026-09-17, MIT). | npm, PyPI |
| A2UI support | AG-UI docs list A2UI as a supported generative UI spec; A2UI surfaces are carried in AG-UI activity events. The exact event shape is confirmed in the M0 spike before the SSE skeleton is written. | docs.ag-ui.com |

### LangGraph and its AG-UI integration

| Item | Finding | Source |
| --- | --- | --- |
| LangGraph | `langgraph` **1.3.5** (2026-12-18, MIT, Python >= 3.11). `langchain-core` 1.9.5. | PyPI |
| AG-UI adapter | Python `ag-ui-langgraph` **0.1.0** (2026-11-27, MIT); JS `@ag-ui/langgraph` 0.0.49. Both are pre-1.0. | PyPI, npm |
| Plan | SyncBud runs LangGraph inside its own FastAPI service and emits its own AG-UI events over its own SSE stream (FR-UI-1, FR-ONB-2 stream tickets). The adapter is evaluated in M1; M0 does not depend on it. | — |

### Found while checking (pinned in later milestones)

| Package | Latest | Note |
| --- | --- | --- |
| next | 16.5.3 | App Router. |
| fastembed | 0.10.0 | Lists `Xenova/ms-marco-MiniLM-L-6-v2` (0.08 GB, Apache-2.0). See ADR-003. |
| ortools | 9.15.6755 | CP-SAT; API checked again in M3. |
| litellm | 1.114.2 | Router in M1. |
| @huggingface/transformers | 4.3.2 | Whisper in M5 (the runbook's "transformers.js"). |
| @xyflow/react | 13.1.0 | Graph editor in M4. |
| py-fsrs | — | Published on PyPI as `fsrs`; checked in M5. |

## Checked and pinned in M1 (2026-12-21)

| Item | Pinned | Finding / note |
| --- | --- | --- |
| litellm | 1.114.2 | `ollama_chat` maps `response_format: json_schema` to Ollama `format` (checked in the installed source). Imported lazily; `LITELLM_LOCAL_MODEL_COST_MAP=True` avoids a network fetch on import. |
| Ollama | 0.40.25 (image digest pinned) | Structured outputs work, but the grammar compiler fails (HTTP 500) on our no-URL regex `pattern`s, so patterns are left out of the grammar and checked afterwards (D-017). Default context 4096; we set `num_ctx` explicitly. |
| langgraph | 1.3.5 | StateGraph used directly; the AG-UI adapter (`ag-ui-langgraph` 0.1.0) was evaluated and not used: SyncBud emits its own `syncbud.compile_progress` CUSTOM events (D-006, D-012). |
| fastembed | 0.10.0 | `BAAI/bge-small-en-v1.5` (384-d) and `Xenova/ms-marco-MiniLM-L-6-v2`, baked into the worker image. |
| @a2ui/web_core | 0.18.0 | v1.0 binder resolves child ids **only** in properties declared as `ChildList` (`CommonSchemas.ChildList` from `@a2ui/web_core/v1_0`); a plain string array renders nothing (D-015). |
| fast-check | 5.0.1 | No default export: `import * as fc from "fast-check"`. |
| OpenTofu | 1.13.12 | CI and docs use the checksum-verified release binary. |
| oracle/oci provider | 10.0.0 (lock file) | `~> 10.0`; `tofu validate` passes. |
| k3s | v1.37.4+k3s1 | Installed by cloud-init (pinned). `appArmorProfile` pod field (k8s >= 1.30) used for kernels. |
| cert-manager | v1.22.0 | Installed through k3s's HelmChart CRD. |
| kubeconform | 0.8.0 | CI manifest validation. |
| Local model candidates | qwen3:4b-instruct-2507-q4_K_M, phi4-mini:3.8b, granite4:3b | See ADR-002 for the choice. |

## Toolchain (local, WSL2)

Recorded at the end of M0 (2026-12-20). Setup: `docs/plans/M0.md`, section 2.

| Tool | Version |
|---|---|
| WSL2 Ubuntu | 24.04.3, kernel 6.6.87 |
| Node | 24.24.0 (fnm, `.nvmrc` = 24) |
| pnpm | 12.30.1 (corepack, `packageManager` in package.json) |
| uv | 0.13.17 |
| Python | 3.12 (`.python-version`) |
| Docker Engine / Compose | 29.0.4 / 2.40.3 |
| NVIDIA driver / Container Toolkit | 576.83 / 1.20.3 (local GPU only, ADR-005) |

## Pinned in M0

Exact versions live in `uv.lock` and `pnpm-lock.yaml`; licenses in `THIRD_PARTY.md`. The ones that matter for compatibility:

| Package | Version | Why pinned this way |
|---|---|---|
| @a2ui/react / @a2ui/web_core | 0.17.1 / 0.18.0 | A2UI v1.0 renderer, exact pins (ADR-001) |
| @ag-ui/core / ag-ui-protocol | 1.0.5 / 1.0.0 | AG-UI 1.0 |
| zod | 3.25.76 | @a2ui/react peer; generated code imports `zod/v4` from it |
| json-schema-to-zod | 2.8.1 | emits zod v4 API |
| datamodel-code-generator | 0.114.0 | Pydantic v2 output with `--formatters builtin` |
| next / react | 16.5.3 / 19.3.1 | |
| typescript | 6.0.3 | TS 7 is not yet supported by typescript-eslint / eslint-config-next. Accepted in M0 review; upgrade when Next supports it. |
| eslint | 9.39.5 | deprecated, but Next's plugins do not support ESLint 10 yet. Accepted in M0 review; upgrade when Next supports it. |
| @vitest/coverage-v8 | 5.1.2 | must match vitest exactly |
| httpx | 0.29.0 | Starlette's TestClient warns it is deprecated (suggests httpx2). Kept for now (M0 review); revisit later. |
| redis (Python) | 5.3.1 | arq 0.28.0 requires redis < 6 |
| fastapi / pydantic | 0.168.3 / 2.14.4 | |
| @playwright/test | 1.66.1 | must match the `mcr.microsoft.com/playwright:v1.66.1-noble` image |

## Container images (pinned by digest in the Dockerfiles and compose)

| Image | Tag |
|---|---|
| python | 3.12-slim-trixie |
| debian | trixie-slim |
| ghcr.io/astral-sh/uv | 0.13.17 |
| node | 24-trixie-slim |
| pgvector/pgvector | pg16-trixie |
| valkey/valkey | 9-alpine |
| ollama/ollama | 0.40.25 |
| ghcr.io/gitleaks/gitleaks | v8.30.1 |
| nsjail (built from source) | 3.6 |
