// Shared fixtures for page tests. Shapes follow packages/schemas (validated in api.test.ts).
import { CATALOG_ID } from "@/a2ui/validate";

export const AIM_ID = "00000000-0000-4000-8000-000000000001";
export const C0 = "00000000-0000-4000-8000-0000000000a0";
export const C1 = "00000000-0000-4000-8000-0000000000a1";

export const me = {
  user_id: "00000000-0000-4000-8000-0000000000ff",
  kind: "guest",
  onboarding_completed: false,
  hosted_notes_opt_in: false,
  teach_plain: false,
};

export const categories = [
  {
    id: "games",
    label: "Games",
    suggestions: [
      { id: "g1", label: "Among Us", description: null },
      { id: "g2", label: "Minecraft", description: null },
    ],
  },
  {
    id: "sports",
    label: "Sports",
    suggestions: [
      { id: "s1", label: "Badminton", description: null },
      { id: "s2", label: "Cricket", description: null },
    ],
  },
];

export const summary = (status: string, extra: Record<string, unknown> = {}) => ({
  aim_id: AIM_ID,
  text: "Bayes' theorem",
  status,
  message: null,
  concept_count: status === "ready" ? 2 : 0,
  created_at: "2026-12-21T10:00:00Z",
  ...extra,
});

export const readyMap = {
  aim: summary("ready"),
  concepts: [
    { concept_id: C0, node_id: "c0", label: "Prior", state: "available" },
    { concept_id: C1, node_id: "c1", label: "Posterior", state: "locked" },
  ],
  start_concept_id: C0,
  sources: [
    { kind: "wikipedia", title: "Bayes' theorem", url: "https://en.wikipedia.org/wiki/Bayes%27_theorem" },
    { kind: "upload", title: "notes.md", url: null },
  ],
  a2ui: [
    { version: "1.0", createSurface: { surfaceId: "map_1", catalogId: CATALOG_ID } },
    {
      version: "1.0",
      updateComponents: {
        surfaceId: "map_1",
        components: [
          {
            id: "root",
            component: "ConceptGraph",
            title: "Concept map",
            nodes: [
              { id: "c0", label: "Prior", kind: "Concept", state: "available" },
              { id: "c1", label: "Posterior", kind: "Concept", state: "locked" },
            ],
            edges: [{ source: "c0", target: "c1", kind: "prereq" }],
            selected: null,
          },
        ],
      },
    },
  ],
};

export const conceptView = (stage: string, answered: number, feedback: unknown = null) => ({
  concept_id: C0,
  aim_id: AIM_ID,
  label: "Prior",
  summary: "Belief before evidence",
  oracle: "math",
  relations: ["prior scales likelihood"],
  stage,
  progress: { answered, correct: answered, total: 4 },
  score: stage === "UNDERSTOOD" ? 0.9 : 0.25 * answered,
  surface_id: `item_${answered}`,
  a2ui: [
    { version: "1.0", createSurface: { surfaceId: `item_${answered}`, catalogId: CATALOG_ID } },
    {
      version: "1.0",
      updateComponents: {
        surfaceId: `item_${answered}`,
        components: [
          {
            id: "root",
            component: "ScenarioCard",
            item_id: `it${answered}`,
            title: `Question ${answered + 1}`,
            prompt: "What is 1/2 + 1/4?",
            media: ["math"],
            answer: { kind: "rational", placeholder: "a fraction like 3/4" },
            judged: false,
            feedback,
          },
          { id: "math", component: "MathBlock", tex: "\\frac{1}{2} + \\frac{1}{4}" },
        ],
      },
    },
  ],
});

/** A worked example with `answered` of its two predictions taken (D-130). */
export const teachView = (answered: number, teach: Record<string, unknown> = {}) => {
  const surfaceId = `lesson_x_${answered}`;
  const check = (k: number) => ({
    id: `ask${k}`,
    component: "PredictionCheck",
    item_id: "lesson-1",
    question: k === 0 ? "What do the numbers add up to?" : "What is the mean?",
    answer: { kind: "integer", placeholder: "a whole number" },
    feedback: k < answered ? { correct: k === 0, message: k === 0 ? "2 + 4 + 9 = 15." : "15 ÷ 3 = 5.", expected: k === 0 ? "15" : "5" } : null,
    shown: k === 1 && answered === 2,
  });
  const open = Math.min(answered, 1);
  const checks = Array.from({ length: open + 1 }, (_, k) => check(k));
  return {
    ...conceptView("TEACH", 0),
    teach: { lesson_id: "lesson-1", done: answered === 2, readiness: 0.5, ready: false, more: answered === 2, ...teach },
    surface_id: surfaceId,
    a2ui: [
      { version: "1.0", createSurface: { surfaceId, catalogId: CATALOG_ID } },
      {
        version: "1.0",
        updateComponents: {
          surfaceId,
          components: [
            {
              id: "root",
              component: "Timeline",
              title: "Worked example",
              intro: "Find the mean of: 2, 4, 9.",
              media: checks.map((c) => c.id),
              lead: null,
              events: checks.map((_, k) => ({ text: `Step text ${k + 1}`, child: k })),
              more: 1 - open,
            },
            ...checks,
          ],
        },
      },
    ],
  };
};
