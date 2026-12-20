# @syncbud/schemas

JSON Schema (draft 2020-12) is the **single source of truth** for every shape that crosses a
boundary: API bodies, A2UI messages, catalog component props, and stored JSON (SRS 9.2).
Pydantic v2 models and zod schemas are **generated**. Never edit `gen-py/` or `gen-ts/` by hand.

```
json/                 the schemas (edit these)
  *.json              domain shapes (UserHobby, Mapping, LearnerState, …)
  api/                request/response bodies
  a2ui/A2uiMessage    A2UI v1.0 message envelope (ADR-001)
  components/         SyncBud catalog component props
examples/valid/<schema path>/*.json     must validate everywhere
examples/invalid/<schema path>/*.json   must be rejected everywhere
gen-py/syncbud_schemas/                 Pydantic (datamodel-code-generator)
gen-ts/src/                             zod (json-schema-to-zod)
```

## Workflow

1. Edit or add a schema in `json/`.
2. Add at least one valid example and, for every constraint you care about, an invalid one.
3. `make codegen`.
4. `make test`. The round-trip tests check that every valid example passes JSON Schema,
   Pydantic and zod and survives a dump/parse round trip, and that every invalid example is
   rejected by all three. CI fails if generated code is stale.

## Schema subset rules

The three validators only agree on a subset of JSON Schema. Stay inside it:

| Don't | Do instead | Why |
|---|---|---|
| `oneOf` | `anyOf` with strict (`additionalProperties: false`), disjoint branches | json-schema-to-zod output does not type-check |
| `propertyNames` | explicit `properties` + `additionalProperties: false` | zod ignores it |
| `minProperties` / `maxProperties` | separate `anyOf` branches with `required` | neither zod nor Pydantic enforces them |
| `format: uri` | `pattern: "^https?://…"` | Pydantic's `AnyUrl` changes the value, so round trips fail |
| lookahead / lookbehind in `pattern` | plain character classes | not portable across Python and JS regex engines |

Every object sets `additionalProperties: false`.

### Text that can reach the screen

Free text shown to learners uses the shared "safe text" pattern
`^(?:[^<>:]|:[^/<>]|:/[^/<>])*(?::|:/)?$` with a `maxLength` (280 for component text): no
`<`, `>` or `://`. This blocks markup and links at the schema level (FR-UI-6). TeX uses a
variant that allows `<` and `>` but still forbids `://`.

## Generated code notes

- json-schema-to-zod 2.8.1 emits the zod **v4** API. zod is pinned at 3.25.76 (a peer of
  `@a2ui/react`), which ships v4 at `zod/v4`, so the generator rewrites the import.
- Python module names follow file paths, e.g. `syncbud_schemas.a2ui.A2uiMessage`.
