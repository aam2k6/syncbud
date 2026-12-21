# Decision log

Small decisions made while working autonomously (Akul, M1 instruction: pick the best option,
record it with the rejected alternatives). Larger ones get an ADR in `docs/adr/`.
Newest last. Format: decision · alternatives rejected · why.

## M1

**D-001 Branch name `m1-aim-compiler`.** Rejected: `m1-plain-loop`. Why: the compiler is the
core of M1; the runbook asks for `m<n>-<short-name>`.

**D-002 Local model candidates: qwen3 4B instruct-2507 (Apache-2.0), phi4-mini 3.8B (MIT),
granite4 3B (Apache-2.0).** Rejected: qwen3.5 4B (4.0 GB file, over the 3 GB Ollama pod limit
and the 3.5 GB VRAM cap), Llama 3.2 3B and Gemma 3 (licenses are not OSI), ministral-3 3B
(3.0 GB file leaves no room for the KV cache). Final pick in ADR-002.

**D-003 ConceptGraph is a hand-drawn SVG plus an accessible list, not `@xyflow/react`.**
Rejected: @xyflow/react now. Why: M1 needs a read-only map; SVG is small, keyboard and
screen-reader friendly and testable in jsdom. @xyflow/react stays the plan for the M4 editor.

**D-004 No vcrpy: cassettes are an in-house record/replay layer.** Rejected: vcrpy (not in
PROMPT section 3, would need approval). Why: we only need to key LLM calls and two HTTP APIs.

**D-005 Default HTTP User-Agent is generic and configurable (`SYNCBUD_HTTP_USER_AGENT`).**
Rejected: hard-coding the repository URL or a contact address. Why: no personal or project
details are sent to outside services by default; Akul sets a contact for production (deploy
steps doc), as Wikimedia's policy asks.

**D-006 A2UI delivery: HTTP snapshots plus live SSE updates.** Endpoints that open a surface
(aim map, concept start, actions) return the validated A2UI messages in the response, and the
same builders publish live updates on the session's SSE stream. Rejected: SSE-only delivery.
Why: stream tickets are single use and a dropped stream would lose a surface; a snapshot makes
every page reload correct. All messages are A2UI v1.0 and validated on both sides (FR-UI-1/3).

**D-007 Ruff ignores E501 (line length) and S311 (non-crypto random).** The formatter already
wraps code at 100 characters; what remains are long prompt strings. `random` is only used for
deterministic, seeded item generation. Rejected: splitting every prompt string; `secrets`
(not deterministic).

**D-008 Code-kernel tests on hosts without nsjail use a test-only trusted subprocess runner.**
The real jail is tested by `make kernels-smoke` inside the container (CI e2e job), which now
also covers execute, trace and the differential check. Rejected: skipping code-kernel tests
when nsjail is missing (logic untested in CI's python job); installing nsjail on CI runners
(builds from source, needs sudo).

**D-009 Test folders are `services/<svc>/tests_<svc>` (api keeps `tests`).** mypy maps every
service's `tests/conftest.py` to the same module name. Rejected: excluding tests from mypy
(tests stay typed), separate mypy runs per service (slower, easy to forget).
