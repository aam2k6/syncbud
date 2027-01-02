import { cleanup, render } from "@testing-library/react";
import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { A2uiView } from "@/a2ui/A2uiView";
import { CATALOG_ID, COMPONENT_SCHEMAS, validateMessages } from "@/a2ui/validate";

// FR-UI-8: random VALID specs for every catalog component render without throwing.
// Text never contains "://" (FR-UI-6) and stays within the schema limits.
const text = (max: number) =>
  fc.string({ minLength: 1, maxLength: max }).filter((s) => !s.includes("://") && s.trim().length > 0);
const id = fc.stringMatching(/^[a-z][a-z0-9_]{0,10}$/);

const node = fc.record({
  id,
  label: text(60),
  kind: fc.constantFrom("Concept", "FailureMode"),
  state: fc.constantFrom("understood", "in_progress", "available", "locked", "pending"),
});

const components: Record<string, fc.Arbitrary<Record<string, unknown>[]>> = {
  FallbackCard: text(200).map((message) => [{ id: "root", component: "FallbackCard", message }]),
  MathBlock: fc
    .record({ tex: fc.constantFrom("x^2", "\\frac{a}{b}", "\\sqrt{2}", "1 + 1"), label: fc.option(text(40), { nil: undefined }) })
    .map((p) => [{ id: "root", component: "MathBlock", ...p }]),
  CodeBlock: fc
    .record({ code: text(300), language: fc.constant("python") })
    .map((p) => [{ id: "root", component: "CodeBlock", ...p }]),
  TraceStepper: fc
    .array(fc.record({ line: fc.integer({ min: 1, max: 5 }), note: text(30), vars: fc.constant([]) }), { minLength: 1, maxLength: 5 })
    .map((steps) => [{ id: "root", component: "TraceStepper", title: "Run", code: "a = 1\nb = 2", steps }]),
  ConceptGraph: fc.uniqueArray(node, { minLength: 1, maxLength: 8, selector: (n) => n.id }).chain((nodes) =>
    fc
      .array(fc.tuple(fc.nat(nodes.length - 1), fc.nat(nodes.length - 1)), { maxLength: 8 })
      .map((pairs) => {
        const edges = pairs
          .filter(([a, b]) => a < b)
          .map(([a, b]) => ({ source: nodes[a]!.id, target: nodes[b]!.id, kind: "prereq" }));
        const unique = [...new Map(edges.map((e) => [`${e.source}-${e.target}`, e])).values()];
        return [{ id: "root", component: "ConceptGraph", title: "Map", nodes, edges: unique, selected: null }];
      }),
  ),
  ScenarioCard: fc
    .record({
      prompt: text(200),
      judged: fc.boolean(),
      choice: fc.boolean(),
      feedback: fc.option(fc.record({ correct: fc.boolean(), message: text(80), expected: text(40) }), { nil: null }),
    })
    .map(({ choice, ...p }) => [
      {
        id: "root",
        component: "ScenarioCard",
        item_id: "it1",
        title: "Question 1",
        media: [],
        answer: choice
          ? { kind: "choice", options: [{ id: "o0", label: "A" }, { id: "o1", label: "B" }] }
          : { kind: "text", placeholder: "answer" },
        ...p,
      },
    ]),
  PredictionCheck: text(120).map((question) => [
    { id: "root", component: "PredictionCheck", item_id: "l1", question, answer: { kind: "rational", placeholder: "" }, feedback: null, shown: false },
  ]),
  Timeline: fc
    .record({
      title: text(60),
      intro: text(200),
      texts: fc.array(text(200), { minLength: 1, maxLength: 6 }),
      question: text(120),
      shown: fc.boolean(),
      more: fc.nat({ max: 5 }),
      feedback: fc.option(fc.record({ correct: fc.boolean(), message: text(80), expected: text(40) }), { nil: null }),
    })
    .map(({ texts, question, shown, feedback, ...p }) => [
      {
        id: "root",
        component: "Timeline",
        media: ["ask"],
        lead: null,
        events: texts.map((t, k) => ({ text: t, child: k === texts.length - 1 ? 0 : null })),
        ...p,
      },
      { id: "ask", component: "PredictionCheck", item_id: "l1", question, answer: { kind: "json", placeholder: "" }, feedback, shown },
    ]),
};

describe("FR-UI-8 every catalog component renders random valid specs", () => {
  it("covers the whole catalog", () => {
    expect(Object.keys(components).sort()).toEqual(Object.keys(COMPONENT_SCHEMAS).sort());
  });

  for (const [name, arb] of Object.entries(components)) {
    it(`${name} never throws and is never replaced`, () => {
      fc.assert(
        fc.property(arb, (comps) => {
          const messages = [
            { version: "1.0", createSurface: { surfaceId: "s", catalogId: CATALOG_ID } },
            { version: "1.0", updateComponents: { surfaceId: "s", components: comps } },
          ];
          const { rejections } = validateMessages(messages);
          expect(rejections).toEqual([]);
          expect(() => render(<A2uiView messages={messages} />)).not.toThrow();
          cleanup();
        }),
        { numRuns: 25 },
      );
    });
  }
});
