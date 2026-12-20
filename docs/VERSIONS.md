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

## Toolchain (local, WSL2)

Node 24 LTS (fnm), pnpm (corepack), uv with Python 3.12, Docker Engine inside Ubuntu, optional NVIDIA Container Toolkit (ADR-005). Exact versions are recorded here at the end of M0; the setup is in `docs/plans/M0.md`, section 2.
