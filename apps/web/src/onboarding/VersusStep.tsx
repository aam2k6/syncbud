"use client";

import { motion, useReducedMotion, type PanInfo } from "framer-motion";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { createElement, useEffect } from "react";
import { categoryIcon } from "@/design/category-icons";
import { learnThrough } from "@/design/learn-through";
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
      <p className={`${lead} text-center`}>
        Round {round}. Tap a card or swipe
        <span className="hidden sm:inline">
          , or press <Keycap dir="left" /> <Keycap dir="right" />
        </span>
        .
      </p>
      <motion.div
        key={`${a.id}-${b.id}`}
        drag={reduce ? false : "x"}
        dragConstraints={{ left: 0, right: 0 }}
        onDragEnd={onSwipe}
        className="mx-auto mt-8 grid max-w-2xl grid-cols-2 gap-4 sm:gap-8"
      >
        <VersusCard hobby={a} dir="left" onPick={() => onChoose(a, b)} />
        <VersusCard hobby={b} dir="right" onPick={() => onChoose(b, a)} />
      </motion.div>
    </div>
  );
}

function Keycap({ dir }: { dir: "left" | "right" }) {
  const Icon = dir === "left" ? ArrowLeft : ArrowRight;
  return (
    <kbd className="inline-grid size-8 place-items-center rounded-md border-2 border-line-strong border-b-4 bg-surface align-middle text-fg">
      <Icon aria-hidden="true" className="size-4" strokeWidth={2.75} />
      <span className="sr-only">{dir === "left" ? "Left arrow key" : "Right arrow key"}</span>
    </kbd>
  );
}

function VersusCard({ hobby, dir, onPick }: { hobby: MockHobby; dir: "left" | "right"; onPick: () => void }) {
  const skin = useSkin(hobby.label);
  const icon = categoryIcon(hobby.category ?? "something_else");
  return (
    <button
      type="button"
      onClick={onPick}
      style={skin}
      className="game-object flex flex-col overflow-hidden bg-surface text-left hover:shadow-stack-lg"
    >
      {/* The card's art: the hobby's skin with its category's icon (DESIGN.md: skins change
          colour only). */}
      <span aria-hidden="true" className="relative grid aspect-[4/3] w-full sm:aspect-[16/10] place-items-center overflow-hidden bg-skin text-on-skin">
        <span className="absolute -right-6 -top-6 size-24 rounded-full border-[6px] border-current opacity-15" />
        <span className="absolute -bottom-8 -left-4 size-20 rotate-12 rounded-2xl border-[6px] border-current opacity-15" />
        {createElement(icon, { className: "relative size-14 sm:size-20", strokeWidth: 1.75 })}
      </span>
      <span className="flex flex-1 flex-col gap-2 p-3 sm:p-4">
        <span className="font-display text-xl font-extrabold leading-tight tracking-tight sm:text-2xl">{hobby.label}</span>
        {hobby.description ? (
          <span className="line-clamp-2 text-sm text-fg-muted">{hobby.description}</span>
        ) : null}
        <span className="mt-auto text-sm text-fg">
          You&rsquo;ll learn through <span className="font-semibold text-skin">{learnThrough(hobby.category)}</span>
        </span>
        <span className="hidden pt-1 sm:block">
          <Keycap dir={dir} />
        </span>
      </span>
    </button>
  );
}
