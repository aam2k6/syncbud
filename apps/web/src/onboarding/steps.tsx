"use client";

import type { OnboardingCategoriesType } from "@syncbud/schemas";
import { motion, useReducedMotion } from "framer-motion";
import { Check } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { HobbyPicker } from "@/components/HobbyPicker";
import { ONBOARDING_CAP, useProfile, type MockHobby } from "@/lib/profile-store";
import { categoryIcon } from "@/design/category-icons";
import { chip, input as inputCls, lead, stepTitle } from "@/design/ui";
import { partsFor } from "@/mock/hobby-parts";
import { MAX_CATEGORIES } from "./flow";

type Categories = OnboardingCategoriesType["categories"];

export function AimStep({ aim, onChange }: { aim: string; onChange: (v: string) => void }) {
  // `autoFocus` is not applied to server-rendered inputs on hydration: focus after mount.
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => input.current?.focus(), []);
  return (
    <div className="space-y-3">
      <label htmlFor="aim" className={`block ${stepTitle}`}>
        What do you want to understand?
      </label>
      <input
        id="aim"
        ref={input}
        value={aim}
        onChange={(e) => onChange(e.target.value)}
        maxLength={500}
        placeholder="e.g. Bayes' theorem, recursion, supply and demand"
        className={inputCls}
      />
      <p className={lead}>Uploading your own notes is coming soon. Not sure yet? You can decide later.</p>
    </div>
  );
}

export function CategoriesStep({
  categories,
  selected,
  onToggle,
}: {
  categories: Categories;
  selected: string[];
  onToggle: (id: string) => void;
}) {
  const reduce = useReducedMotion();
  return (
    <div>
      <h2 className={stepTitle}>Pick what you love</h2>
      <p className={lead}>
        Choose 1 to {MAX_CATEGORIES}. {selected.length} chosen.
      </p>
      <ul className="mt-6 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        {categories.map((c) => {
          const Icon = categoryIcon(c.id);
          const on = selected.includes(c.id);
          const full = !on && selected.length >= MAX_CATEGORIES;
          return (
            <li key={c.id}>
              <motion.button
                type="button"
                aria-pressed={on}
                disabled={full}
                onClick={() => onToggle(c.id)}
                // Card flip (FR-HOB-8): a full turn, so the card ends facing forward.
                animate={reduce ? undefined : { rotateY: on ? 360 : 0 }}
                transition={{ duration: 0.4, ease: [0.2, 0.8, 0.2, 1] }}
                style={{ transformStyle: "preserve-3d" }}
                className={`game-object relative flex h-32 w-full flex-col items-start justify-between p-4 text-left disabled:cursor-not-allowed disabled:opacity-50 disabled:shadow-none ${
                  on ? "bg-primary-soft" : "bg-surface hover:bg-primary-soft/50"
                }`}
              >
                <span className="flex w-full flex-col items-start justify-between gap-3">
                  <Icon aria-hidden="true" className="size-9 text-primary" strokeWidth={1.75} />
                  <span className="font-display text-lg font-semibold leading-tight">{c.label}</span>
                </span>
                {on ? (
                  <span aria-hidden="true" className="absolute right-3 top-3 grid size-6 place-items-center rounded-full bg-primary text-on-primary">
                    <Check className="size-4" strokeWidth={3} />
                  </span>
                ) : null}
              </motion.button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function FavouritesStep({
  categories,
  selected,
  teachPlain,
  onTeachPlain,
}: {
  categories: Categories;
  selected: string[];
  teachPlain: boolean;
  onTeachPlain: (v: boolean) => void;
}) {
  const { hobbies, add, deepen } = useProfile();
  const [notice, setNotice] = useState("");
  const latest = hobbies[hobbies.length - 1] ?? null;
  const full = hobbies.length >= ONBOARDING_CAP;

  return (
    <div className="space-y-5">
      <div>
        <h2 className={stepTitle}>Your favourites</h2>
        <p className={lead}>
          Pick up to {ONBOARDING_CAP}. They drop into your loadout below.
        </p>
      </div>
      <HobbyPicker
        categories={categories}
        onlyCategories={selected}
        chosen={hobbies.flatMap((h) => (h.qid ? [h.label, h.qid] : [h.label]))}
        disabled={full}
        onPick={(p) => {
          const res = add(
            { qid: p.qid, label: p.label, path: [p.categoryLabel, p.label], status: p.seed ? "ready" : "resolving", source: "onboarding", category: p.category, description: p.description },
            ONBOARDING_CAP,
          );
          if (res.ok) {
            onTeachPlain(false);
            setNotice(`${p.label} added to your loadout.`);
          } else setNotice(res.reason);
        }}
      />
      {latest ? (
        <div className="panel p-4" role="group" aria-label={`Optional: favourite part of ${latest.label}`}>
          <p className="font-semibold">Optional: what do you like most about {latest.label}?</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {partsFor(categoryFor(categories, latest)).map((part) => (
              <button
                key={part}
                type="button"
                aria-pressed={latest.path[2] === part}
                onClick={() => deepen(latest.id, part)}
                className={chip}
              >
                {part}
              </button>
            ))}
          </div>
        </div>
      ) : null}
      <label className="flex min-h-11 items-center gap-3 text-base">
        <input
          className="size-5 accent-[var(--color-primary)]"
          type="checkbox"
          checked={teachPlain}
          disabled={hobbies.length > 0}
          onChange={(e) => onTeachPlain(e.target.checked)}
        />
        Teach me plain (no hobby for now; you can add hobbies later)
      </label>
      <p role="status" aria-live="polite" className="text-sm text-fg">
        {notice}
      </p>
    </div>
  );
}

function categoryFor(categories: Categories, h: MockHobby): string {
  return categories.find((c) => c.label === h.path[0])?.id ?? "something_else";
}
