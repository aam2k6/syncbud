"use client";

import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { useId, useState } from "react";
import { StatusChip } from "@/components/StatusChip";
import { useProfile, type MockHobby } from "@/lib/profile-store";
import { partsFor } from "@/mock/hobby-parts";

const LEVELS = ["L0", "L1", "L2", "L3"];

export function HobbyRow({ hobby, index, total }: { hobby: MockHobby; index: number; total: number }) {
  const { remove, move, deepen } = useProfile();
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: hobby.id });
  const [panel, setPanel] = useState<"none" | "deeper" | "remove">("none");
  const [purge, setPurge] = useState(false);
  const purgeId = useId();
  const category = hobby.path[0] ?? "";

  return (
    <li
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={`rounded-xl border border-ink-100 bg-white p-3 ${isDragging ? "shadow-lg" : ""}`}
      data-testid="hobby-row"
    >
      <div className="flex items-start gap-3">
        <button
          type="button"
          className="mt-1 cursor-grab rounded px-1 text-ink-600"
          aria-label={`Reorder ${hobby.label}. Press space to pick up, arrows to move, space to drop.`}
          {...attributes}
          {...listeners}
        >
          ⠿
        </button>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">{hobby.label}</span>
            <StatusChip status={hobby.status} />
          </div>
          <nav aria-label={`${hobby.label} path`} className="mt-1 text-xs text-ink-600">
            {hobby.path.map((p, i) => (
              <span key={`${p}-${i}`}>
                {i > 0 ? " › " : ""}
                <abbr title={LEVELS[i]} className="no-underline">
                  {p}
                </abbr>
              </span>
            ))}
          </nav>
          <div className="mt-2 flex flex-wrap gap-2 text-sm">
            <button type="button" className="rounded-full bg-ink-100 px-3 py-1" onClick={() => setPanel(panel === "deeper" ? "none" : "deeper")} aria-expanded={panel === "deeper"}>
              Go deeper
            </button>
            <button type="button" className="rounded-full bg-ink-100 px-3 py-1" onClick={() => setPanel(panel === "remove" ? "none" : "remove")} aria-expanded={panel === "remove"}>
              Remove
            </button>
            <button type="button" className="rounded-full px-2 py-1 text-ink-700 disabled:opacity-40" onClick={() => move(index, index - 1)} disabled={index === 0} aria-label={`Move ${hobby.label} up`}>
              ↑
            </button>
            <button type="button" className="rounded-full px-2 py-1 text-ink-700 disabled:opacity-40" onClick={() => move(index, index + 1)} disabled={index === total - 1} aria-label={`Move ${hobby.label} down`}>
              ↓
            </button>
          </div>
        </div>
      </div>
      {panel === "deeper" ? (
        <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label={`Favourite part of ${hobby.label}`}>
          {partsFor(categoryId(category)).map((part) => (
            <button
              key={part}
              type="button"
              aria-pressed={hobby.path[2] === part}
              onClick={() => {
                deepen(hobby.id, part);
                setPanel("none");
              }}
              className="rounded-full border border-ink-300 px-3 py-1 text-sm aria-pressed:border-brand-600 aria-pressed:bg-brand-50"
            >
              {part}
            </button>
          ))}
        </div>
      ) : null}
      {panel === "remove" ? (
        <div className="mt-3 rounded-lg bg-bad-50 p-3 text-sm">
          <p>Remove {hobby.label}? It will not be used for new concepts.</p>
          <label htmlFor={purgeId} className="mt-2 flex items-center gap-2">
            <input id={purgeId} type="checkbox" checked={purge} onChange={(e) => setPurge(e.target.checked)} />
            Also delete history for this hobby
          </label>
          <div className="mt-2 flex gap-2">
            <button type="button" className="rounded-full bg-bad-700 px-3 py-1 font-semibold text-white" onClick={() => remove(hobby.id, purge)}>
              Remove {hobby.label}
            </button>
            <button type="button" className="rounded-full px-3 py-1" onClick={() => setPanel("none")}>
              Cancel
            </button>
          </div>
        </div>
      ) : null}
    </li>
  );
}

const CATEGORY_IDS: Record<string, string> = {
  "TV and film": "tv_film",
  "Anime and manga": "anime_manga",
  Sports: "sports",
  Music: "music",
  Games: "games",
  "Books and stories": "books_stories",
  "Cooking and food": "cooking_food",
  "Fitness and outdoors": "fitness_outdoors",
  "Art and craft": "art_craft",
  "Tech and making": "tech_making",
  "Science and nature": "science_nature",
};
const categoryId = (label: string) => CATEGORY_IDS[label] ?? "something_else";
