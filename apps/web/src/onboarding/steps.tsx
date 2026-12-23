"use client";

import type { OnboardingCategoriesType } from "@syncbud/schemas";
import { motion, useReducedMotion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { HobbyPicker } from "@/components/HobbyPicker";
import { ONBOARDING_CAP, useProfile, type MockHobby } from "@/lib/profile-store";
import { partsFor } from "@/mock/hobby-parts";
import { MAX_CATEGORIES } from "./flow";

type Categories = OnboardingCategoriesType["categories"];

export function AimStep({ aim, onChange }: { aim: string; onChange: (v: string) => void }) {
  // `autoFocus` is not applied to server-rendered inputs on hydration: focus after mount.
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => input.current?.focus(), []);
  return (
    <div className="space-y-3">
      <label htmlFor="aim" className="block text-2xl font-bold">
        What do you want to understand?
      </label>
      <input
        id="aim"
        ref={input}
        value={aim}
        onChange={(e) => onChange(e.target.value)}
        maxLength={500}
        placeholder="e.g. Bayes' theorem, recursion, supply and demand"
        className="w-full rounded-xl border border-line-strong bg-surface px-4 py-3 text-lg"
      />
      <p className="text-sm text-fg-muted">Uploading your own notes is coming soon. Not sure yet? You can decide later.</p>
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
      <h2 className="text-2xl font-bold">Pick what you love</h2>
      <p className="mt-1 text-sm text-fg-muted">
        Choose 1 to {MAX_CATEGORIES}. {selected.length} chosen.
      </p>
      <ul className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {categories.map((c, i) => {
          const on = selected.includes(c.id);
          const full = !on && selected.length >= MAX_CATEGORIES;
          return (
            <li key={c.id}>
              <motion.button
                type="button"
                aria-pressed={on}
                disabled={full}
                onClick={() => onToggle(c.id)}
                animate={reduce ? undefined : { rotateY: on ? 180 : 0 }}
                transition={{ duration: 0.25 }}
                style={{ transformStyle: "preserve-3d" }}
                className={`flex h-24 w-full items-center justify-center rounded-2xl border-2 p-3 text-center font-semibold transition-colors disabled:opacity-50 ${
                  on ? "border-primary bg-primary text-on-primary" : "border-line bg-surface hover:border-primary"
                }`}
              >
                <span style={{ transform: on && !reduce ? "rotateY(180deg)" : undefined }}>
                  <span aria-hidden="true" className="mr-1 inline-block w-6 rounded bg-surface/20 text-xs">
                    {i + 1}
                  </span>
                  {c.label}
                </span>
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
        <h2 className="text-2xl font-bold">Your favourites</h2>
        <p className="mt-1 text-sm text-fg-muted">
          Pick up to {ONBOARDING_CAP}. They drop into your loadout below.
        </p>
      </div>
      <HobbyPicker
        categories={categories}
        onlyCategories={selected}
        chosen={hobbies.map((h) => h.label)}
        disabled={full}
        onPick={(p) => {
          const res = add(
            { label: p.label, path: [p.categoryLabel, p.label], status: p.seed ? "ready" : "resolving", source: "onboarding" },
            ONBOARDING_CAP,
          );
          if (res.ok) {
            onTeachPlain(false);
            setNotice(`${p.label} added to your loadout.`);
          } else setNotice(res.reason);
        }}
      />
      {latest ? (
        <div className="rounded-xl bg-primary-soft p-3" role="group" aria-label={`Optional: favourite part of ${latest.label}`}>
          <p className="text-sm font-medium">Optional: what do you like most about {latest.label}?</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {partsFor(categoryFor(categories, latest)).map((part) => (
              <button
                key={part}
                type="button"
                aria-pressed={latest.path[2] === part}
                onClick={() => deepen(latest.id, part)}
                className="rounded-full border border-line-strong bg-surface px-3 py-1 text-sm aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-on-primary"
              >
                {part}
              </button>
            ))}
          </div>
        </div>
      ) : null}
      <label className="flex items-center gap-2 text-sm">
        <input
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
