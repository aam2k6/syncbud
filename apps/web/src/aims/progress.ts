"use client";

import { CompileProgress, type CompileProgressType } from "@syncbud/schemas";
import { useCallback, useState } from "react";
import { useSessionStream } from "@/lib/stream";

// "partial": the map is usable, but some concepts are still being prepared (D-032).
export const TERMINAL = new Set(["ready", "partial", "failed", "refused", "needs_rephrase"]);
/** Statuses whose map can be opened. */
export const HAS_MAP = new Set(["ready", "partial"]);

export const STAGE_WORDS: Record<string, string> = {
  queued: "Waiting for a free compiler",
  safety: "Checking the aim",
  classify: "Working out what kind of aim this is",
  grounding: "Reading sources",
  candidates: "Drafting concept maps",
  consensus: "Keeping what the drafts agree on",
  validate: "Checking the map",
  details: "Adding the key ideas",
  kernels: "Checking exercises",
  ready: "Ready",
  partial: "Partly ready",
  failed: "Failed",
  refused: "Not available",
  needs_rephrase: "Needs rephrasing",
};

/** Latest compile progress per aim from the live stream (`syncbud.compile_progress`). */
export function useCompileProgress() {
  const [byAim, setByAim] = useState<Record<string, CompileProgressType>>({});
  const onEvent = useCallback((e: unknown) => {
    const ev = e as { type?: string; name?: string; value?: unknown };
    if (ev.type !== "CUSTOM" || ev.name !== "syncbud.compile_progress") return;
    const parsed = CompileProgress.safeParse(ev.value);
    if (parsed.success) setByAim((m) => ({ ...m, [parsed.data.aim_id]: parsed.data }));
  }, []);
  const stream = useSessionStream(onEvent);
  return { byAim, stream };
}
