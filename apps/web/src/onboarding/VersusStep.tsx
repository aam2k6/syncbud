"use client";

import { motion, useReducedMotion, type PanInfo } from "framer-motion";
import { useEffect } from "react";
import { useSkin } from "@/design/theme";
import { lead, stepTitle } from "@/design/ui";
import type { MockHobby } from "@/lib/profile-store";

/** One "Which would you rather learn through?" match-up. Tap, swipe or arrow keys (SRS 4.2). */
export function VersusStep({
  pair,
  round,
  onChoose,
}: {
  pair: [MockHobby, MockHobby];
  round: number;
  onChoose: (winner: MockHobby, loser: MockHobby) => void;
}) {
  const [a, b] = pair;
  const reduce = useReducedMotion();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement) return;
      if (e.key === "ArrowLeft") onChoose(a, b);
      if (e.key === "ArrowRight") onChoose(b, a);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [a, b, onChoose]);

  const onSwipe = (_: unknown, info: PanInfo) => {
    if (info.offset.x < -80) onChoose(a, b);
    if (info.offset.x > 80) onChoose(b, a);
  };

  return (
    <div>
      <h2 className={`${stepTitle} text-center`}>Which would you rather learn through?</h2>
      <p className={`${lead} text-center`}>Round {round}. Tap a card, swipe, or use the arrow keys.</p>
      <motion.div
        key={`${a.id}-${b.id}`}
        drag={reduce ? false : "x"}
        dragConstraints={{ left: 0, right: 0 }}
        onDragEnd={onSwipe}
        className="mx-auto mt-8 grid max-w-2xl grid-cols-2 gap-4 sm:gap-8"
      >
        <VersusCard hobby={a} keyHint="Left arrow" onPick={() => onChoose(a, b)} />
        <VersusCard hobby={b} keyHint="Right arrow" onPick={() => onChoose(b, a)} />
      </motion.div>
    </div>
  );
}

function VersusCard({ hobby, keyHint, onPick }: { hobby: MockHobby; keyHint: string; onPick: () => void }) {
  const skin = useSkin(hobby.label);
  return (
    <button
      type="button"
      onClick={onPick}
      style={skin}
      className="game-object flex aspect-[3/4] flex-col justify-between overflow-hidden bg-skin-soft text-left hover:shadow-stack-lg"
    >
      <span aria-hidden="true" className="h-3 w-full bg-skin" />
      <span className="px-4 font-display text-2xl font-extrabold leading-tight tracking-tight sm:text-3xl">{hobby.label}</span>
      <span className="px-4 pb-4 text-sm text-fg-muted">
        <span className="hidden sm:inline">{keyHint}</span>
      </span>
    </button>
  );
}
