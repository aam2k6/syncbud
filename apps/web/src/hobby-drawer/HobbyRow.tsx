"use client";

import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { ArrowDown, ArrowUp, GripVertical } from "lucide-react";
import { useId, useState } from "react";
import { useSkin } from "@/design/theme";
import { button, chip } from "@/design/ui";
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
  const skin = useSkin(hobby.label);

  return (
    <li
      ref={setNodeRef}
      style={{ ...skin, transform: CSS.Transform.toString(transform), transition }}
      className={`relative overflow-hidden rounded-panel border bg-surface py-3 pl-4 pr-3 ${
        isDragging ? "z-10 border-edge shadow-stack" : "border-line"
      }`}
      data-testid="hobby-row"
    >
      <span aria-hidden="true" className="absolute inset-y-0 left-0 w-1.5 bg-skin" />
      <div className="flex items-start gap-2">
        <button
          type="button"
          className="grid size-9 shrink-0 cursor-grab place-items-center rounded-panel text-fg-muted hover:bg-sunken"
          aria-label={`Reorder ${hobby.label}. Press space to pick up, arrows to move, space to drop.`}
          {...attributes}
          {...listeners}
        >
          <GripVertical aria-hidden="true" className="size-5" />
        </button>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-display text-lg font-bold leading-tight">{hobby.label}</span>
            <StatusChip status={hobby.status} />
          </div>
          <nav aria-label={`${hobby.label} path`} className="mt-1 text-xs text-fg-muted">
            {hobby.path.map((p, i) => (
              <span key={`${p}-${i}`}>
                {i > 0 ? " › " : ""}
                <abbr title={LEVELS[i]} className="no-underline">
                  {p}
                </abbr>
              </span>
            ))}
          </nav>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
            <button type="button" className="inline-flex min-h-9 items-center gap-1 rounded-panel border border-line-strong bg-surface px-3 font-semibold text-fg hover:border-primary hover:text-primary aria-expanded:border-primary aria-expanded:bg-primary-soft" onClick={() => setPanel(panel === "deeper" ? "none" : "deeper")} aria-expanded={panel === "deeper"}>
              Go deeper
            </button>
            <button type="button" className="inline-flex min-h-9 items-center gap-1 rounded-panel border border-line-strong bg-surface px-3 font-semibold text-fg hover:border-primary hover:text-primary aria-expanded:border-primary aria-expanded:bg-primary-soft" onClick={() => setPanel(panel === "remove" ? "none" : "remove")} aria-expanded={panel === "remove"}>
              Remove
            </button>
            <span className="flex-1" />
            <button type="button" className="grid size-9 place-items-center rounded-panel text-fg hover:bg-sunken disabled:opacity-40" onClick={() => move(index, index - 1)} disabled={index === 0} aria-label={`Move ${hobby.label} up`}>
              <ArrowUp aria-hidden="true" className="size-4" />
            </button>
            <button type="button" className="grid size-9 place-items-center rounded-panel text-fg hover:bg-sunken disabled:opacity-40" onClick={() => move(index, index + 1)} disabled={index === total - 1} aria-label={`Move ${hobby.label} down`}>
              <ArrowDown aria-hidden="true" className="size-4" />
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
              className={chip}
            >
              {part}
            </button>
          ))}
        </div>
      ) : null}
      {panel === "remove" ? (
        <div className="mt-3 rounded-panel bg-bad-soft p-3 text-sm text-fg">
          <p>Remove {hobby.label}? It will not be used for new concepts.</p>
          <label htmlFor={purgeId} className="mt-2 flex items-center gap-2">
            <input id={purgeId} className="size-4 accent-[var(--color-bad)]" type="checkbox" checked={purge} onChange={(e) => setPurge(e.target.checked)} />
            Also delete history for this hobby
          </label>
          <div className="mt-2 flex gap-2">
            <button type="button" className={`${button.destructive} min-h-9 text-sm`} onClick={() => remove(hobby.id, purge)}>
              Remove {hobby.label}
            </button>
            <button type="button" className={`${button.quiet} min-h-9 px-2`} onClick={() => setPanel("none")}>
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
