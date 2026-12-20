# ADR-001: Pin A2UI v1.0 and use the official React renderer

- Status: Accepted (version and renderer). Integration details are confirmed by the M0 spike and appended below.
- Date: 2026-12-20
- Decided by: Akul

## Context

FR-UI-1 pinned the A2UI v0.9 envelope. On 2026-12-15, A2UI v1.0 became the current specification, and the project moved from `google/A2UI` to `a2ui-project/a2ui`. The official React renderer `@a2ui/react` (0.17.1, Apache-2.0, built on `@a2ui/web_core` 0.18.0) renders v0.9, v0.9.1 and v1.0 surfaces and supports custom catalogs. See `docs/VERSIONS.md`.

## Decision

- Pin the **A2UI v1.0** specification. The pinned version lives in `packages/schemas`.
- Use **`@a2ui/react` with `@a2ui/web_core`**, exact versions (no `^`), and register SyncBud's own catalog (SRS 8.2). The basic catalog is not exposed to agents.
- Keep an adapter layer in `apps/web/src/a2ui/` (SRS A-3). Components and pages import only from the adapter, never from `@a2ui/*` directly, so the renderer can be swapped for an in-house interpreter without touching components.
- zod validation (generated from `packages/schemas`) runs in the adapter before messages reach the A2UI message processor. An invalid component becomes the FallbackCard and is logged (FR-UI-3).
- Hobby theme tokens are applied by the app from the selected hobby, not carried in `createSurface` (v1.0 removed `theme`; FR-UI-5).
- SRS FR-UI-1, FR-UI-2, 1.5 and 8, and PROMPT.md section 3 are updated to match.

## Consequences

- The renderer is 0.x and releases every 2–3 weeks. Upgrades are deliberate: bump the pin, run the contract tests on recorded streams and the fast-check fuzz suite (FR-UI-8), then update `docs/VERSIONS.md`.
- If the M0 spike shows the renderer cannot accept validation in front of it or cannot render a custom component safely, this ADR is superseded by one choosing the in-house interpreter. The adapter layer makes that a contained change.

## M0 spike results

(To be filled in during M0: custom catalog registration, fallback behaviour on invalid specs, and the AG-UI event that carries A2UI messages.)
