// A recorded A2UI v1.0 stream for the adapter demo and tests. It contains one
// deliberately invalid component (an unknown "Script" type) to show the fallback.
export const RECORDED_STREAM: readonly unknown[] = [
  { version: "1.0", createSurface: { surfaceId: "demo", catalogId: "https://syncbud.dev/catalogs/learning/v1.json" } },
  {
    version: "1.0",
    updateComponents: {
      surfaceId: "demo",
      components: [
        { id: "root", component: "MathBlock", tex: "P(A \\mid B) = \\frac{P(B \\mid A)\\,P(A)}{P(B)}", label: "Bayes' theorem" },
      ],
    },
  },
  { version: "1.0", createSurface: { surfaceId: "broken", catalogId: "https://syncbud.dev/catalogs/learning/v1.json" } },
  {
    version: "1.0",
    updateComponents: {
      surfaceId: "broken",
      components: [{ id: "root", component: "Script", src: "https://evil.example/x.js" }],
    },
  },
];
