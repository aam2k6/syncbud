"use client";

import { AnimatePresence, motion } from "framer-motion";
import { StatusChip } from "@/components/StatusChip";
import { ONBOARDING_CAP, useProfile } from "@/lib/profile-store";

/** Five-slot loadout bar (SRS 4.2). Picks drop in with a slot-fill animation. */
export function LoadoutBar() {
  const { hobbies, remove } = useProfile();
  const slots = Array.from({ length: ONBOARDING_CAP }, (_, i) => hobbies[i] ?? null);
  return (
    <div className="fixed inset-x-0 bottom-0 z-20 border-t border-ink-100 bg-white/95 backdrop-blur" data-testid="loadout-bar">
      <div className="mx-auto max-w-5xl px-4 py-3">
        <p className="sr-only" aria-live="polite">
          {hobbies.length} of {ONBOARDING_CAP} hobby slots filled
        </p>
        <ol className="grid grid-cols-5 gap-2" aria-label="Your loadout">
          {slots.map((h, i) => (
            <li
              key={h?.id ?? `empty-${i}`}
              className="flex min-h-16 flex-col items-center justify-center rounded-xl border-2 border-dashed border-ink-300 p-1 text-center text-xs"
            >
              <AnimatePresence mode="popLayout">
                {h ? (
                  <motion.div
                    key={h.id}
                    initial={{ scale: 0.6, opacity: 0 }}
                    animate={{ scale: 1, opacity: 1 }}
                    exit={{ scale: 0.6, opacity: 0 }}
                    className="flex w-full flex-col items-center gap-1"
                  >
                    <span className="line-clamp-2 font-semibold">{h.label}</span>
                    <StatusChip status={h.status} />
                    <button type="button" className="text-[11px] text-ink-700 underline" onClick={() => remove(h.id, false)} aria-label={`Remove ${h.label} from loadout`}>
                      remove
                    </button>
                  </motion.div>
                ) : (
                  <span className="text-ink-600">Slot {i + 1}</span>
                )}
              </AnimatePresence>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
