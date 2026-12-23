"use client";

import { useSkin } from "@/design/theme";
import { lead, stepTitle } from "@/design/ui";
import type { MockHobby } from "@/lib/profile-store";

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
 * Preview (SRS 4.2 step 5): the top hobby's skin around the concept map. From M3 the preview
 * waits at most 10 s for a verified mapping and never shows an unverified one (FR-HOB-7).
 */
export function PreviewStep({ top, aim, teachPlain }: { top: MockHobby | null; aim: string; teachPlain: boolean }) {
  const hobby = top && !teachPlain ? top : null;
  const skin = useSkin(hobby?.label ?? null);
  const pos = Object.fromEntries(MOCK_MAP.map((n) => [n.id, n]));
  return (
    <div style={skin} data-testid="preview">
      <h2 className={stepTitle}>{hobby ? `Ready to learn through ${hobby.label}` : "Ready to learn"}</h2>
      <p className={lead}>{aim ? `Your aim: ${aim}` : "You can add an aim from Home."}</p>
      <div className="mt-6 rounded-game border-2 border-skin bg-skin-soft p-5 sm:p-8">
        <svg viewBox="0 0 300 200" role="img" aria-label="Example concept map" className="mx-auto w-full max-w-md">
          {MOCK_EDGES.map(([from, to]) => (
            <line
              key={`${from}-${to}`}
              x1={pos[from]!.x}
              y1={pos[from]!.y}
              x2={pos[to]!.x}
              y2={pos[to]!.y}
              stroke="var(--color-skin)"
              strokeWidth="2"
            />
          ))}
          {MOCK_MAP.map((n) => (
            <g key={n.id}>
              <circle cx={n.x} cy={n.y} r="32" fill="var(--color-surface)" stroke="var(--color-skin)" strokeWidth="2.5" />
              <text x={n.x} y={n.y + 4} textAnchor="middle" fontSize="11" fontWeight="600" fill="var(--color-fg)">
                {n.label}
              </text>
            </g>
          ))}
        </svg>
        <p className="mt-4 text-center text-sm text-fg">This map uses example concepts. Yours is being built now.</p>
      </div>
    </div>
  );
}
