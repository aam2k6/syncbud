// Schema round-trip on the zod side (SRS 9.2). Mirrors tests/test_schemas_roundtrip.py.
import { readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import type { ZodType } from "zod/v4";
import * as generated from "../gen-ts/src/index";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

// Constraints json-schema-to-zod does not generate; enforced elsewhere.
const ZOD_GAPS = new Set<string>([]);

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((n: string) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? walk(p) : p.endsWith(".json") ? [p] : [];
  });
}

const schemaTitles = new Map<string, string>(
  walk(join(root, "json")).map((p) => [
    relative(join(root, "json"), p).replace(/\.json$/, ""),
    (JSON.parse(readFileSync(p, "utf8")) as { title: string }).title,
  ]),
);

function zodFor(key: string): ZodType {
  const title = schemaTitles.get(key);
  const schema = title ? (generated as Record<string, unknown>)[title] : undefined;
  if (!schema) throw new Error(`no zod schema for ${key}`);
  return schema as ZodType;
}

function examples(kind: "valid" | "invalid") {
  const base = join(root, "examples", kind);
  return walk(base).map((p) => ({
    key: relative(base, dirname(p)),
    name: relative(base, p),
    data: JSON.parse(readFileSync(p, "utf8")) as unknown,
  }));
}

describe("zod round-trip", () => {
  it("covers every schema with a valid example", () => {
    const covered = new Set(examples("valid").map((e) => e.key));
    expect([...schemaTitles.keys()].filter((k) => !covered.has(k))).toEqual([]);
  });

  for (const ex of examples("valid")) {
    it(`accepts ${ex.name} unchanged`, () => {
      const parsed = zodFor(ex.key).parse(ex.data);
      expect(parsed).toEqual(ex.data);
    });
  }

  for (const ex of examples("invalid")) {
    it(`rejects ${ex.name}`, () => {
      if (ZOD_GAPS.has(ex.name)) return;
      expect(zodFor(ex.key).safeParse(ex.data).success).toBe(false);
    });
  }
});
