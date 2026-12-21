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
