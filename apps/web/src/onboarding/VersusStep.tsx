"use client";

import { motion, useReducedMotion, type PanInfo } from "framer-motion";
import { useEffect } from "react";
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
      <h2 className="text-2xl font-bold">Which would you rather learn through?</h2>
      <p className="mt-1 text-sm text-ink-600">
        Round {round} · tap a card, swipe, or press ← / →
      </p>
      <motion.div
        key={`${a.id}-${b.id}`}
        drag={reduce ? false : "x"}
        dragConstraints={{ left: 0, right: 0 }}
        onDragEnd={onSwipe}
        className="mt-6 grid grid-cols-2 gap-4"
      >
        {[
          { h: a, other: b, side: "←" },
          { h: b, other: a, side: "→" },
        ].map(({ h, other, side }) => (
          <button
            key={h.id}
            type="button"
            onClick={() => onChoose(h, other)}
            className="flex h-40 flex-col items-center justify-center rounded-2xl border-2 border-ink-100 bg-white p-4 text-xl font-bold shadow-sm hover:border-brand-600"
          >
            {h.label}
            <span className="mt-2 text-sm font-normal text-ink-600" aria-hidden="true">
              {side}
            </span>
          </button>
        ))}
      </motion.div>
    </div>
  );
}
