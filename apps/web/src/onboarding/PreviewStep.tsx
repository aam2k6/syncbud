"use client";

import { SkeletonMap } from "@/aims/CompileSteps";
import { useSkin } from "@/design/theme";
import { lead, stepTitle } from "@/design/ui";
import type { MockHobby } from "@/lib/profile-store";

/**
 * Preview (SRS 4.2 step 5): the top hobby's skin around the place the concept map will take.
 * It never shows example or unverified concepts (FR-HOB-7, design review 2026-12-24): until a
 * real map exists it says honestly what happens next. From M3 it shows a verified,
 * hobby-mapped teaser, waiting at most 10 s for one.
 */
export function PreviewStep({ top, aim, teachPlain }: { top: MockHobby | null; aim: string; teachPlain: boolean }) {
  const hobby = top && !teachPlain ? top : null;
  const skin = useSkin(hobby?.label ?? null);
  const hasAim = aim.trim().length >= 3;
  const next = [
    hasAim ? "We build your concept map. Usually 1–2 minutes." : "Add an aim from Home whenever you like.",
    hobby
      ? `We match its concepts to ${hobby.label} and show only the matches we have checked.`
      : "You learn each concept with plain examples.",
    "You start with the first concept on the map.",
  ];
  return (
    <div style={skin} data-testid="preview">
      <h2 className={stepTitle}>{hobby ? `Ready to learn through ${hobby.label}` : "Ready to learn"}</h2>
      <p className={lead}>{hasAim ? `Your aim: ${aim.trim()}` : "No aim yet."}</p>
      <div className="mt-6 grid gap-6 rounded-game border-2 border-skin bg-skin-soft p-5 sm:grid-cols-2 sm:p-8">
        <div>
          <p className="font-display text-lg font-bold">When you press Start</p>
          <ol className="mt-3 space-y-3">
            {next.map((line, i) => (
              <li key={line} className="flex gap-3 text-sm text-fg">
                <span
                  aria-hidden="true"
                  className="grid size-6 shrink-0 place-items-center rounded-full bg-skin text-xs font-bold text-on-skin"
                >
                  {i + 1}
                </span>
                <span>{line}</span>
              </li>
            ))}
          </ol>
        </div>
        <div className="flex flex-col items-center justify-center gap-2">
          <SkeletonMap />
          <p className="text-center text-sm text-fg">Your own map appears here, not an example.</p>
        </div>
      </div>
    </div>
  );
}
