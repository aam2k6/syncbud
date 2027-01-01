"use client";

// Shared picker for onboarding Favourites and the drawer's Add (FR-PROF-2).
// Built-in chips match at once; the server adds Wikidata results with descriptions (FR-HOB-3).
import type { OnboardingCategoriesType } from "@syncbud/schemas";
import { useId, useMemo, useState } from "react";
import { chip as chipCls } from "@/design/ui";
import { sameHobby } from "@/lib/profile-store";
import { useHobbySearch, type HobbyHit } from "@/lib/hobby-search";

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
  /** The hobbies already in the profile. */
  chosen: { qid?: string; label: string }[];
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
  const search = useHobbySearch(query);
  const found = search && search !== "searching" ? search : null;
  const local = new Set(matches.map(({ s }) => s.id));
  const more = (found?.hits ?? []).filter((h) => !local.has(h.qid));
  /** A built-in hobby found under another name keeps its own category. */
  const home = (h: HobbyHit) =>
    categories.find((c) => c.suggestions.some((s) => s.id === h.qid || s.follow_ups?.some((f) => f.id === h.qid)));
  const has = (qid: string, label: string) => chosen.some((x) => sameHobby(x, { qid, label }));
  const isPicked = (s: Chip) => has(s.id, s.label);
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
        className={chipCls}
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
            className="w-full rounded-lg border border-line-strong bg-surface px-3 py-2 placeholder:text-fg-muted"
          />
        </div>
        {query.length >= 2 ? (
          <div className="mt-3 flex flex-wrap gap-2">
            {matches.map(({ c, s }) => chip(c, s, `m-${c.id}-${s.id}`))}
            {!matches.some(({ s }) => s.label.toLowerCase() === query) ? (
              <button
                type="button"
                disabled={disabled}
                onClick={() => {
                  onPick({ label: q.trim(), category: "something_else", categoryLabel: "Something else", seed: false });
                  setQ("");
                }}
                className="inline-flex min-h-10 items-center rounded-full border border-dashed border-primary px-4 text-sm text-primary-strong disabled:opacity-50"
              >
                Add “{q.trim()}”
              </button>
            ) : null}
          </div>
        ) : null}
        {query.length >= 2 ? (
          <div className="mt-3" data-testid="search-results">
            <p role="status" className="text-sm text-fg-muted">
              {search === "searching"
                ? "Searching…"
                : found?.error
                  ? found.error
                  : found?.incomplete
                    ? "The full search is not answering right now. You can still add your hobby by name."
                    : found && more.length === 0 && matches.length === 0
                      ? "Nothing found. You can still add your hobby by name."
                      : found && more.length > 0
                        ? "More results: pick the one you mean."
                        : "Pick a match above, or add your own."}
            </p>
            {more.length > 0 ? (
              <ul className="mt-2 grid gap-2 sm:grid-cols-2">
                {more.map((h) => {
                  const picked = has(h.qid, h.label);
                  // with one category open, a result most likely belongs to it
                  const c = home(h) ?? (shown.length === 1 ? shown[0] : undefined);
                  return (
                    <li key={h.qid}>
                      <button
                        type="button"
                        disabled={disabled && !picked}
                        aria-pressed={picked}
                        onClick={() =>
                          !picked &&
                          onPick({
                            qid: h.qid,
                            label: h.label,
                            category: c?.id ?? "something_else",
                            categoryLabel: c?.label ?? "Something else",
                            seed: h.seed,
                            description: h.description ?? undefined,
                          })
                        }
                        className="flex min-h-11 w-full flex-col rounded-panel border border-line-strong bg-surface px-4 py-2 text-left hover:border-primary aria-pressed:border-primary aria-pressed:bg-primary-soft disabled:opacity-50"
                      >
                        <span className="text-sm font-semibold text-fg">{h.label}</span>
                        {h.description ? <span className="text-xs text-fg-muted">{h.description}</span> : null}
                      </button>
                    </li>
                  );
                })}
              </ul>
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
