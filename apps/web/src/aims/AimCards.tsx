"use client";

import type { AimSummaryType, CompileProgressType } from "@syncbud/schemas";
import Link from "next/link";
import { HAS_MAP, STAGE_WORDS } from "./progress";

const STATUS_STYLE: Record<string, string> = {
  ready: "bg-ok-soft text-ok",
  partial: "bg-warn-soft text-warn",
  failed: "bg-bad-soft text-bad",
  refused: "bg-bad-soft text-bad",
  needs_rephrase: "bg-warn-soft text-warn",
  queued: "bg-primary-soft text-primary-strong",
  compiling: "bg-primary-soft text-primary-strong",
};

export function AimCards({ aims, progress }: { aims: AimSummaryType[]; progress: Record<string, CompileProgressType> }) {
  if (aims.length === 0) return <p className="text-sm text-fg-muted">No aims yet. Type one above to build your first concept map.</p>;
  return (
    <ul className="grid gap-3" data-testid="aim-list">
      {aims.map((a) => {
        const live = progress[a.aim_id];
        const status = a.status === "compiling" && live ? STAGE_WORDS[live.stage] ?? "Compiling" : (STAGE_WORDS[a.status] ?? a.status);
        return (
          <li key={a.aim_id}>
            <Link href={`/aims/${a.aim_id}`} className="flex items-center justify-between gap-3 rounded-panel border border-line px-4 py-3 hover:border-primary">
              <span className="font-semibold">{a.text}</span>
              <span className="flex shrink-0 items-center gap-2 text-xs">
                {HAS_MAP.has(a.status) ? <span className="text-fg-muted">{a.concept_count} concepts</span> : null}
                <span className={`rounded-full px-2 py-0.5 font-semibold ${STATUS_STYLE[a.status] ?? "bg-sunken"}`}>{status}</span>
              </span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
