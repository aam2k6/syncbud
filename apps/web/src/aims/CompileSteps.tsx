"use client";

import { Check } from "lucide-react";
import { useEffect, useState } from "react";

/** Learner-facing compile steps (design review, 2026-12-24): plain words, no internals.
 * Each compile stage maps to one step; "consensus" belongs to drafting. */
export const COMPILE_STEPS = [
  { stages: ["safety"], label: "Checking your aim" },
  { stages: ["classify"], label: "Working out what kind of aim it is" },
  { stages: ["grounding"], label: "Reading sources" },
  { stages: ["candidates", "consensus"], label: "Drafting your concept map" },
  { stages: ["validate"], label: "Checking the map" },
  { stages: ["details"], label: "Adding the key ideas" },
  { stages: ["kernels"], label: "Checking the exercises" },
] as const;

/** Index of the step a stage belongs to: -1 while queued, the step count once done. */
export function stepIndex(stage: string): number {
  if (stage === "ready" || stage === "partial") return COMPILE_STEPS.length;
  return COMPILE_STEPS.findIndex((s) => (s.stages as readonly string[]).includes(stage));
}

/** After this long, say so honestly: the local fallback on CPU takes minutes (ADR-007). */
export const SLOW_AFTER_S = 180;

/** The waiting panel: what is happening, how long it usually takes, and a step checklist. */
export function CompileSteps({ stage, conceptsSoFar }: { stage: string; conceptsSoFar: number }) {
  const current = stepIndex(stage);
  const [started] = useState(() => Date.now());
  const [now, setNow] = useState(started);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 15_000);
    return () => clearInterval(t);
  }, []);
  const slow = (now - started) / 1000 > SLOW_AFTER_S;
  return (
    <div>
      <p className="font-display text-xl font-bold tracking-tight">Building your concept map</p>
      <p className="mt-1 text-sm text-fg-muted">
        {slow
          ? "This is taking longer than usual. You can leave this page: your map keeps building and appears on Home."
          : "Usually 1–2 minutes."}
        {conceptsSoFar > 0 ? ` ${conceptsSoFar} concepts so far.` : ""}
      </p>
      <ol className="mt-4 space-y-2" aria-label="Steps">
        {COMPILE_STEPS.map((s, i) => {
          const state = i < current ? "done" : i === current ? "now" : "todo";
          return (
            <li key={s.label} className="flex items-center gap-3 text-sm" aria-current={state === "now" ? "step" : undefined}>
              <span
                aria-hidden="true"
                className={`grid size-6 shrink-0 place-items-center rounded-full border-2 ${
                  state === "done"
                    ? "border-ok bg-ok text-surface"
                    : state === "now"
                      ? "border-primary bg-primary-soft"
                      : "border-line-strong bg-surface"
                }`}
              >
                {state === "done" ? <Check className="size-3.5" strokeWidth={3} /> : null}
                {state === "now" ? <span className="size-2 animate-pulse rounded-full bg-primary motion-reduce:animate-none" /> : null}
              </span>
              <span className={state === "now" ? "font-semibold text-fg" : state === "done" ? "text-fg" : "text-fg-muted"}>
                {s.label}
                <span className="sr-only">{state === "done" ? " (done)" : state === "now" ? " (in progress)" : ""}</span>
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/** A label-free placeholder of a concept map: shapes only, never example concepts (FR-HOB-7). */
/** A label-free outline of a concept map. `found` nodes fill in with the skin colour as the
 * build finds concepts (one per concept, all of them from 6 up); the rest keep pulsing. */
export function SkeletonMap({ found = 0 }: { found?: number }) {
  const nodes = [
    [60, 40],
    [190, 30],
    [320, 50],
    [120, 120],
    [260, 125],
    [190, 200],
  ] as const;
  const edges = [
    [0, 3],
    [1, 3],
    [1, 4],
    [2, 4],
    [3, 5],
    [4, 5],
  ] as const;
  const lit = (i: number) => i < found;
  const ease = "transition-[fill,stroke] duration-500 motion-reduce:transition-none";
  return (
    <svg viewBox="0 0 380 240" aria-hidden="true" data-found={Math.min(found, nodes.length)} className="w-full max-w-lg">
      {edges.map(([a, b]) => (
        <line
          key={`${a}-${b}`}
          x1={nodes[a][0]}
          y1={nodes[a][1]}
          x2={nodes[b][0]}
          y2={nodes[b][1]}
          className={ease}
          stroke={lit(a) && lit(b) ? "var(--color-skin)" : "var(--color-line-strong)"}
          strokeWidth="2"
          strokeDasharray={lit(a) && lit(b) ? undefined : "6 6"}
        />
      ))}
      {nodes.map(([x, y], i) => (
        <rect
          key={`${x}-${y}`}
          x={x - 44}
          y={y - 16}
          width="88"
          height="32"
          rx="16"
          data-lit={lit(i) || undefined}
          className={`${ease} ${lit(i) ? "" : "animate-pulse motion-reduce:animate-none"}`}
          fill={lit(i) ? "var(--color-skin-soft)" : "var(--color-sunken)"}
          stroke={lit(i) ? "var(--color-skin)" : "var(--color-line-strong)"}
          strokeWidth="2"
        />
      ))}
    </svg>
  );
}
