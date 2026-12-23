"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { X } from "lucide-react";
import { StatusChip } from "@/components/StatusChip";
import { ONBOARDING_CAP, useProfile } from "@/lib/profile-store";

/** Five-slot loadout bar (SRS 4.2). Picks drop in with a slot-fill animation. */
export function LoadoutBar() {
  const { hobbies, remove } = useProfile();
  const reduce = useReducedMotion();
  const slots = Array.from({ length: ONBOARDING_CAP }, (_, i) => hobbies[i] ?? null);
  return (
    <div className="fixed inset-x-0 bottom-0 z-20 border-t-2 border-edge bg-canvas/95 backdrop-blur" data-testid="loadout-bar">
      <div className="mx-auto max-w-5xl px-4 py-3">
        <p className="sr-only" aria-live="polite">
          {hobbies.length} of {ONBOARDING_CAP} hobby slots filled
        </p>
        {/* Mobile: fixed-width slots that scroll sideways; from sm: five equal columns. */}
        <ol className="-mx-4 flex gap-3 overflow-x-auto px-4 pb-1 pt-2 sm:mx-0 sm:grid sm:grid-cols-5 sm:overflow-visible sm:px-0" aria-label="Your loadout">
          {slots.map((h, i) => (
            <li
              key={h?.id ?? `empty-${i}`}
              className={`relative flex min-h-20 w-32 shrink-0 flex-col sm:w-auto items-center justify-center rounded-game p-1.5 text-center text-xs ${
                h ? "" : "border-2 border-dashed border-line-strong bg-sunken"
              }`}
            >
              <AnimatePresence mode="popLayout">
                {h ? (
                  <motion.div
                    key={h.id}
                    // The one orchestrated moment (DESIGN.md): the card drops into its slot.
                    initial={reduce ? false : { y: -28, scale: 0.7, opacity: 0 }}
                    animate={{ y: 0, scale: 1, opacity: 1 }}
                    exit={{ scale: 0.7, opacity: 0 }}
                    transition={{ type: "spring", stiffness: 520, damping: 26 }}
                    className="game-object absolute inset-0 flex flex-col items-center justify-center gap-1 bg-reward p-1.5 text-on-reward"
                  >
                    <span className="line-clamp-2 break-words px-5 font-display text-sm font-bold leading-tight">{h.label}</span>
                    <StatusChip status={h.status} />
                    <button
                      type="button"
                      className="absolute right-1 top-1 grid size-6 place-items-center rounded-full border-2 border-edge bg-surface text-fg"
                      onClick={() => remove(h.id, false)}
                      aria-label={`Remove ${h.label} from loadout`}
                    >
                      <X aria-hidden="true" className="size-3.5" strokeWidth={3} />
                    </button>
                  </motion.div>
                ) : (
                  <>
                    <span aria-hidden="true" className="font-display text-lg font-bold text-fg-muted">
                      {i + 1}
                    </span>
                    <span className="sr-only">Slot {i + 1}, empty</span>
                  </>
                )}
              </AnimatePresence>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
