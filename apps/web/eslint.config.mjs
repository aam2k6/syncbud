import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const config = [
  ...nextVitals,
  ...nextTs,
  { ignores: [".next/**", "playwright-report/**", "test-results/**", "next-env.d.ts"] },
  {
    // FR-UI-6: all text is rendered as plain, React-escaped text. Raw HTML is never injected;
    // the single reviewed exception (KaTeX output with trust:false) carries a disable comment.
    rules: { "react/no-danger": "error" },
  },
  {
    // FR-UI-4: components that compute (ParamSim, PredictionCheck, IconArray) must call kernel
    // endpoints, never compute truths in the client. Ban math libraries in the catalog.
    files: ["src/a2ui/**/*.ts", "src/a2ui/**/*.tsx"],
    rules: {
      "no-restricted-imports": [
        "error",
        { patterns: ["mathjs", "mathjs/*", "decimal.js", "big.js", "fraction.js", "algebrite"] },
      ],
    },
  },
];

export default config;
