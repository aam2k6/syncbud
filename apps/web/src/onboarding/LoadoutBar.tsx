"use client";

import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ChevronsRight, X } from "lucide-react";
import { useEffect, useRef } from "react";
import { StatusChip } from "@/components/StatusChip";
import { ONBOARDING_CAP, useProfile } from "@/lib/profile-store";

/** Five-slot loadout bar (SRS 4.2). Picks drop in with a slot-fill animation. */
export function LoadoutBar() {
  const { hobbies, remove } = useProfile();
  const reduce = useReducedMotion();
  const slots = Array.from({ length: ONBOARDING_CAP }, (_, i) => hobbies[i] ?? null);
  const bar = useRef<HTMLDivElement>(null);
  // Publish the tray's height as --tray-h, so pages leave room for it and pin their actions
  // above it (D-068). ResizeObserver: the height changes with the viewport and the font size.
  useEffect(() => {
    const el = bar.current;
    const root = document.documentElement;
    if (!el) return;
    const set = () => root.style.setProperty("--tray-h", `${el.offsetHeight}px`);
    set();
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(set);
    ro?.observe(el);
    return () => {
      ro?.disconnect();
      root.style.removeProperty("--tray-h");
    };
  }, []);
  return (
    <div ref={bar} className="fixed inset-x-0 bottom-0 z-20 border-t-2 border-edge bg-canvas/95 backdrop-blur" data-testid="loadout-bar">
      <div className="mx-auto max-w-5xl px-4 py-3">
        <p className="sr-only" aria-live="polite">
          {hobbies.length} of {ONBOARDING_CAP} hobby slots filled
        </p>
        {/* Mobile: a count and a scroll cue, compact slots that scroll sideways under a fading
            edge; from sm: five equal columns (design review, 2026-12-24). */}
        <div aria-hidden="true" className="mb-1.5 flex items-center justify-between text-xs font-semibold text-fg-muted sm:hidden">
          <span>
            Your loadout: {hobbies.length} of {ONBOARDING_CAP}
          </span>
          <span className="inline-flex items-center gap-0.5">
            Swipe <ChevronsRight className="size-3.5" />
          </span>
        </div>
        <div className="relative">
        <ol className="-mx-4 flex snap-x scroll-px-4 gap-2 overflow-x-auto px-4 pb-1 pt-1 sm:mx-0 sm:grid sm:grid-cols-5 sm:gap-3 sm:overflow-visible sm:px-0 sm:pt-2" aria-label="Your loadout">
          {slots.map((h, i) => (
            <li
              key={h?.id ?? `empty-${i}`}
              className={`relative flex min-h-16 w-32 shrink-0 snap-start flex-col items-center justify-center rounded-game p-1.5 text-center text-xs sm:min-h-20 sm:w-auto ${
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
                    className="game-object absolute inset-0 flex flex-col items-start justify-center gap-1 bg-reward py-1.5 pl-2 pr-7 text-left text-on-reward sm:items-center sm:px-7 sm:text-center"
                  >
                    {/* The label keeps clear of the remove button on both sides of it. */}
                    <span className="line-clamp-2 w-full font-display text-sm font-bold leading-tight break-words">{h.label}</span>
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
        <span aria-hidden="true" className="pointer-events-none absolute inset-y-0 -right-4 w-10 bg-gradient-to-l from-canvas sm:hidden" />
        </div>
      </div>
    </div>
  );
}
