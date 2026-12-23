"use client";

import type { MockHobby } from "@/lib/profile-store";

/** A stable hue per hobby: the M0 stand-in for hobby theme tokens (FR-UI-5 arrives in M3). */
export function hueFor(label: string): number {
  let h = 0;
  for (const ch of label) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return h;
}

const MOCK_MAP = [
  { id: "a", label: "Prior", x: 60, y: 50 },
  { id: "b", label: "Likelihood", x: 240, y: 50 },
  { id: "c", label: "Evidence", x: 60, y: 150 },
  { id: "d", label: "Posterior", x: 240, y: 150 },
];
const MOCK_EDGES = [
  ["a", "d"],
  ["b", "d"],
  ["c", "d"],
] as const;

/**
 * Preview (SRS 4.2 step 5). M0 shows a mock theme around a mock concept map. From M3 the
 * preview waits at most 10 s for a verified mapping and never shows an unverified one (FR-HOB-7).
 */
export function PreviewStep({ top, aim, teachPlain }: { top: MockHobby | null; aim: string; teachPlain: boolean }) {
  const hue = top && !teachPlain ? hueFor(top.label) : 226;
  const pos = Object.fromEntries(MOCK_MAP.map((n) => [n.id, n]));
  return (
    <div
      className="rounded-2xl p-5"
      style={{ background: `hsl(${hue} 80% 96%)`, borderColor: `hsl(${hue} 64% 42%)` }}
      data-testid="preview"
    >
      <h2 className="text-2xl font-bold">
        {top && !teachPlain ? `Ready to learn through ${top.label}` : "Ready to learn"}
      </h2>
      <p className="mt-1 text-sm text-fg">
        {aim ? `Your aim: ${aim}` : "You can add an aim from Home."} This preview uses example data.
      </p>
      <svg viewBox="0 0 300 200" role="img" aria-label="Example concept map" className="mt-4 w-full max-w-md">
        {MOCK_EDGES.map(([from, to]) => (
          <line key={`${from}-${to}`} x1={pos[from]!.x} y1={pos[from]!.y} x2={pos[to]!.x} y2={pos[to]!.y} stroke={`hsl(${hue} 64% 42%)`} strokeWidth="2" />
        ))}
        {MOCK_MAP.map((n) => (
          <g key={n.id}>
            <circle cx={n.x} cy={n.y} r="30" fill="white" stroke={`hsl(${hue} 64% 42%)`} strokeWidth="2" />
            <text x={n.x} y={n.y + 4} textAnchor="middle" fontSize="11" fill="var(--color-fg)">
              {n.label}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}
