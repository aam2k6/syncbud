"use client";

import type { AimSummaryType, CompileProgressType } from "@syncbud/schemas";
import Link from "next/link";
import { HAS_MAP, STAGE_WORDS } from "./progress";

const STATUS_STYLE: Record<string, string> = {
  ready: "bg-ok-50 text-ok-700",
  partial: "bg-warn-50 text-warn-700",
  failed: "bg-bad-50 text-bad-700",
  refused: "bg-bad-50 text-bad-700",
  needs_rephrase: "bg-warn-50 text-warn-700",
  queued: "bg-brand-50 text-brand-700",
  compiling: "bg-brand-50 text-brand-700",
};

export function AimCards({ aims, progress }: { aims: AimSummaryType[]; progress: Record<string, CompileProgressType> }) {
  if (aims.length === 0) return <p className="text-sm text-ink-600">No aims yet. Type one above to build your first concept map.</p>;
  return (
    <ul className="grid gap-3" data-testid="aim-list">
      {aims.map((a) => {
        const live = progress[a.aim_id];
        const status = a.status === "compiling" && live ? STAGE_WORDS[live.stage] ?? "Compiling" : (STAGE_WORDS[a.status] ?? a.status);
        return (
          <li key={a.aim_id}>
            <Link href={`/aims/${a.aim_id}`} className="flex items-center justify-between gap-3 rounded-xl border border-ink-100 px-4 py-3 hover:border-brand-600">
              <span className="font-semibold">{a.text}</span>
              <span className="flex shrink-0 items-center gap-2 text-xs">
                {HAS_MAP.has(a.status) ? <span className="text-ink-600">{a.concept_count} concepts</span> : null}
                <span className={`rounded-full px-2 py-0.5 font-semibold ${STATUS_STYLE[a.status] ?? "bg-ink-100"}`}>{status}</span>
              </span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
