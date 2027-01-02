import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import * as fc from "fast-check";
import { describe, expect, it, vi } from "vitest";
import { A2uiView } from "@/a2ui/A2uiView";
import type { LearningAction } from "@/a2ui/adapter";
import { layout } from "@/a2ui/learning-components";
import { CATALOG_ID, COMPONENT_SCHEMAS, validateMessages } from "@/a2ui/validate";

const create = (s = "s") => ({ version: "1.0", createSurface: { surfaceId: s, catalogId: CATALOG_ID } });
const update = (components: unknown[], s = "s") => ({ version: "1.0", updateComponents: { surfaceId: s, components } });

const choiceCard = {
  id: "root",
  component: "ScenarioCard",
  item_id: "it1",
  title: "Question 1",
  prompt: "Which is a prior?",
  media: [],
  answer: { kind: "choice", options: [{ id: "o0", label: "Belief before data" }, { id: "o1", label: "Data" }] },
  judged: true,
  feedback: null,
};

const textCard = {
  id: "root",
  component: "ScenarioCard",
  item_id: "it2",
  prompt: "What does f([1, 2]) return?",
  media: ["code", "trace"],
  answer: { kind: "json", placeholder: "a Python value" },
  judged: false,
  feedback: null,
};
const code = { id: "code", component: "CodeBlock", code: "def f(xs):\n    return len(xs)\n", language: "python" };
const trace = {
  id: "trace",
  component: "TraceStepper",
  title: "Traced run",
  code: "def f(xs):\n    return len(xs)",
  steps: [
    { line: 1, note: "call", vars: [{ name: "xs", value: "[1, 2]" }] },
    { line: 2, note: "line", vars: [] },
  ],
};

function renderWith(messages: unknown[]) {
  const actions: LearningAction[] = [];
  const onAction = vi.fn((a: LearningAction) => actions.push(a));
  render(<A2uiView messages={messages} onAction={onAction} />);
  return actions;
}

describe("FR-UI-3 the gate knows every M1 component", () => {
  it("registers the learning catalog", () => {
    expect(Object.keys(COMPONENT_SCHEMAS).sort()).toEqual(
      ["CodeBlock", "ConceptGraph", "FallbackCard", "MathBlock", "PredictionCheck", "ScenarioCard", "Timeline", "TraceStepper"].sort(),
    );
  });

  it("passes valid components and replaces broken ones", () => {
    const broken = { ...choiceCard, answer: { kind: "choice", options: [] } };
    const { messages, rejections } = validateMessages([update([choiceCard, code, trace]), update([broken])]);
    expect(rejections).toHaveLength(1);
    const second = messages[1] as { updateComponents: { components: { component: string }[] } };
    expect(second.updateComponents.components[0]?.component).toBe("FallbackCard");
  });

  it("FR-UI-6 rejects URLs in any text field of the new components", () => {
    const bad = [
      { ...code, code: "fetch('https://evil.example')" },
      { ...choiceCard, prompt: "go to http://x" },
      { ...trace, steps: [{ line: 1, note: "javascript://x", vars: [] }] },
    ];
    const { rejections } = validateMessages([update(bad)]);
    expect(rejections).toHaveLength(3);
  });

  it("treats inherited names such as __proto__ as unknown components (fuzz finding)", () => {
    for (const component of ["__proto__", "constructor", "toString", "hasOwnProperty", "valueOf"]) {
      const { messages, rejections } = validateMessages([update([{ id: "root", component }])]);
      expect(rejections).toHaveLength(1);
      const comps = (messages[0] as { updateComponents: { components: { component: string }[] } }).updateComponents.components;
      expect(comps[0]!.component).toBe("FallbackCard");
    }
  });

  it("never throws and never lets an unknown component through (fuzz)", () => {
    const anyComponent = fc.record({
      id: fc.oneof(fc.string(), fc.constantFrom("root", "a")),
      component: fc.oneof(fc.string(), fc.constantFrom(...Object.keys(COMPONENT_SCHEMAS), "Script", "Iframe")),
      prompt: fc.string(),
      tex: fc.string(),
    });
    fc.assert(
      fc.property(fc.array(fc.oneof(fc.anything(), fc.constant(create()), fc.array(anyComponent).map((cs) => update(cs)))), (raw) => {
        const { messages } = validateMessages(raw);
        for (const m of messages) {
          const comps = (m as { updateComponents?: { components: { component: string }[] } }).updateComponents?.components ?? [];
          for (const c of comps) expect(Object.keys(COMPONENT_SCHEMAS)).toContain(c.component);
        }
      }),
      { numRuns: 300 },
    );
  });
});

describe("ScenarioCard", () => {
  it("dispatches submit_answer with the chosen option and shows the judged label", async () => {
    const actions = renderWith([create(), update([choiceCard])]);
    expect(await screen.findByText("judged, not proven")).toBeTruthy();
    const check = screen.getByRole("button", { name: "Check" });
    expect((check as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("Belief before data"));
    fireEvent.click(check);
    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]).toMatchObject({ name: "submit_answer", surfaceId: "s", componentId: "root", context: { item_id: "it1", answer: "o0" } });
  });

  it("submits typed answers with Enter, skips, and renders code and trace media", async () => {
    const actions = renderWith([create(), update([textCard, code, trace])]);
    const input = await screen.findByPlaceholderText("a Python value");
    expect(screen.getByText("checked exactly")).toBeTruthy();
    expect(screen.getAllByText(/return len\(xs\)/).length).toBeGreaterThan(0);
    fireEvent.change(input, { target: { value: " 2 " } });
    fireEvent.keyDown(input, { key: "Enter" });
    fireEvent.click(screen.getByRole("button", { name: "Skip" }));
    await waitFor(() => expect(actions).toHaveLength(2));
    expect(actions[0]?.context).toEqual({ item_id: "it2", answer: "2" });
    expect(actions[1]?.name).toBe("skip");
    // trace stepping
    expect(screen.getByText("Step 1 of 2")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Step 2 of 2")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByText("Step 1 of 2")).toBeTruthy();
  });

  it("shows feedback and locks an answered card", async () => {
    renderWith([create(), update([{ ...choiceCard, feedback: { correct: false, message: "Not quite.", expected: "Belief before data" } }])]);
    expect(await screen.findByText("Answer: Belief before data")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Check" })).toBeNull();
  });
});

describe("ConceptGraph", () => {
  const graph = {
    id: "root",
    component: "ConceptGraph",
    title: "Concept map",
    nodes: [
      { id: "c0", label: "Probability basics", kind: "Concept", state: "understood" },
      { id: "c1", label: "Conditional probability with a very long label indeed", kind: "Concept", state: "available" },
      { id: "c2", label: "Posterior", kind: "Concept", state: "locked" },
    ],
    edges: [
      { source: "c0", target: "c1", kind: "prereq" },
      { source: "c1", target: "c2", kind: "prereq" },
    ],
    selected: "c1",
  };

  it("lays out prerequisite layers", () => {
    const { pos, width, height } = layout(graph.nodes, graph.edges);
    expect([pos.get("c0")?.x, pos.get("c1")?.x, pos.get("c2")?.x]).toEqual([0, 1, 2]);
    expect([width, height]).toEqual([3, 1]);
  });

  it("renders an accessible list and dispatches open_concept", async () => {
    const actions = renderWith([create(), update([graph])]);
    const list = await screen.findByTestId("concept-list");
    expect(list.textContent).toContain("Understood");
    expect(list.textContent).toContain("Needs earlier concepts");
    fireEvent.click(screen.getByRole("button", { name: /Posterior/ }));
    await waitFor(() => expect(actions[0]).toMatchObject({ name: "open_concept", context: { node_id: "c2" } }));
    expect(screen.getByTestId("concept-graph-svg")).toBeTruthy();
  });
});
