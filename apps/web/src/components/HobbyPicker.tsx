"use client";

// Shared picker for onboarding Favourites and the drawer's Add (FR-PROF-2).
// M0 searches the mock suggestion chips locally; M2 adds the Wikidata typeahead (FR-HOB-3).
import type { OnboardingCategoriesType } from "@syncbud/schemas";
import { useId, useMemo, useState } from "react";

type Category = OnboardingCategoriesType["categories"][number];
type Suggestion = Category["suggestions"][number];
type Chip = Pick<Suggestion, "id" | "label" | "description">;

export interface Picked {
  /** Wikidata QID of a seed chip: the same item from two cards is one hobby (D-067). */
  qid?: string;
  label: string;
  category: string;
  categoryLabel: string;
  seed: boolean;
  description?: string;
}

export function HobbyPicker({
  categories,
  onlyCategories,
  chosen,
  onPick,
  disabled,
}: {
  categories: Category[];
  onlyCategories?: string[];
  /** Labels and QIDs already in the profile. */
  chosen: string[];
  onPick: (p: Picked) => void;
  disabled?: boolean;
}) {
  const [q, setQ] = useState("");
  const inputId = useId();
  const shown = onlyCategories?.length ? categories.filter((c) => onlyCategories.includes(c.id)) : categories;
  const query = q.trim().toLowerCase();
  const matches = useMemo(
    () =>
      query.length < 2
        ? []
        : categories.flatMap((c) =>
            c.suggestions
              .flatMap((s): Chip[] => [s, ...(s.follow_ups ?? [])])
              .filter((s) => s.label.toLowerCase().includes(query))
              .map((s) => ({ c, s })),
          ),
    [categories, query],
  );
  const lower = chosen.map((x) => x.toLowerCase());

  const isPicked = (s: Chip) => lower.includes(s.label.toLowerCase()) || chosen.includes(s.id);
  const chip = (c: Category, s: Chip, key: string) => {
    const { label } = s;
    const description = s.description ?? undefined;
    const picked = isPicked(s);
    return (
      <button
        key={key}
        type="button"
        disabled={disabled && !picked}
        aria-pressed={picked}
        onClick={() => !picked && onPick({ qid: s.id, label, category: c.id, categoryLabel: c.label, seed: true, description })}
        className={`rounded-full border px-3 py-1.5 text-sm transition ${
          picked
            ? "border-primary bg-primary text-on-primary"
            : "border-line-strong bg-surface text-fg hover:border-primary disabled:opacity-50"
        }`}
      >
        {label}
      </button>
    );
  };

  return (
    <div className="space-y-5">
      <div>
        <label htmlFor={inputId} className="block text-sm font-medium text-fg">
          Search for any hobby
        </label>
        <div className="mt-1 flex gap-2">
          <input
            id={inputId}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            maxLength={80}
            placeholder="e.g. badminton, One Piece, sourdough"
            className="w-full rounded-lg border border-line-strong bg-surface px-3 py-2"
          />
        </div>
        {query.length >= 2 ? (
          <div className="mt-3 flex flex-wrap gap-2" aria-live="polite">
            {matches.map(({ c, s }) => chip(c, s, `m-${c.id}-${s.id}`))}
            {!matches.some(({ s }) => s.label.toLowerCase() === query) ? (
              <button
                type="button"
                disabled={disabled}
                onClick={() => {
                  onPick({ label: q.trim(), category: "something_else", categoryLabel: "Something else", seed: false });
                  setQ("");
                }}
                className="rounded-full border border-dashed border-primary px-3 py-1.5 text-sm text-primary-strong disabled:opacity-50"
              >
                Add “{q.trim()}”
              </button>
            ) : null}
          </div>
        ) : null}
      </div>
      {shown.map((c) => (
        <section key={c.id} aria-labelledby={`${inputId}-${c.id}`}>
          <h3 id={`${inputId}-${c.id}`} className="mb-2 text-sm font-semibold text-fg">
            {c.label}
          </h3>
          <div className="flex flex-wrap gap-2">{c.suggestions.map((s) => chip(c, s, s.id))}</div>
          {c.suggestions
            .filter((s) => isPicked(s) && s.follow_ups?.length)
            .map((s) => (
              <div key={`f-${s.id}`} className="mt-3 flex flex-wrap items-center gap-2" data-testid="follow-ups">
                <span className="text-sm text-fg-muted">More specific than {s.label}:</span>
                {(s.follow_ups ?? []).map((f) => chip(c, f, `f-${s.id}-${f.id}`))}
              </div>
            ))}
        </section>
      ))}
    </div>
  );
}
