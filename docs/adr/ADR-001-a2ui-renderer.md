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

Run on 2026-12-20 with `@a2ui/react` 0.17.1, `@a2ui/web_core` 0.18.0, `@ag-ui/core` 1.0.5 and Python `ag-ui-protocol` 1.0.0. The decision stands.

**Custom catalog.** Works. `new Catalog("https://syncbud.dev/catalogs/learning/v1.json", "1.0", [components], [])` with components from `createComponentImplementation(api, render)`. M0 registers `MathBlock` (KaTeX, `trust: false`) and `FallbackCard`. `apps/web/src/a2ui/catalog.tsx`.

**Validation in front of the processor.** Required, and it works. The processor (`new MessageProcessor([catalog], handler, { version: "v1.0", reportErrorsOnly: true, errorHandler })`) rejects bad props for a *known* component with a structured `VALIDATION_FAILED` error, but it **silently accepts an unknown component type**. So the adapter (`apps/web/src/a2ui/validate.ts`) checks every message against the generated zod schema first:
- an invalid or unknown component is replaced by a `FallbackCard` with the same id;
- any other invalid message (wrong version, foreign catalog, malformed) is dropped;
- every rejection is logged; nothing throws.

Covered by vitest (`tests/a2ui.test.tsx`) and Playwright (`e2e/a2ui.spec.ts`), which render a recorded v1.0 stream containing one `Script` component and assert that the MathBlock renders, the fallback card shows, and there are no page errors and no axe violations. `/dev/a2ui` shows it.

**AG-UI transport.** AG-UI 1.0 has no standard event for A2UI. (CopilotKit's "a2ui-surface" is only a CSS class.) SyncBud's convention, in `services/core/syncbud_core/a2ui`:
- one `ACTIVITY_SNAPSHOT` event per batch of A2UI messages for a surface;
- `activityType: "a2ui"`, `messageId` = the surface id, `content: {"messages": [...]}`, `replace: false`;
- the server validates every message with the generated Pydantic model before encoding, and refuses a batch that targets another surface.

The browser trades its bearer token for a 60 s single-use stream ticket, then opens `EventSource` on `/v1/stream?ticket=…`. It validates every event with `@ag-ui/core`'s `EventSchema`.

**Schema-subset rules found on the way** (so JSON Schema, Pydantic and zod agree; detail in `packages/schemas/README.md`): `anyOf` with strict, disjoint branches instead of `oneOf`; explicit properties instead of `propertyNames`; a `^https?://` pattern instead of `format: uri`; no lookaround in patterns. json-schema-to-zod 2.8.1 emits zod v4 code, so the generated files import `zod/v4`, which zod 3.25.76 ships. zod 3.25.76 is pinned for `@a2ui/react`'s peer dependency.
