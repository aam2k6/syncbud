"use client";

// "+ Add / Edit Hobbies" drawer (FR-PROF-1, FR-PROF-2). A side panel on desktop and a
// bottom sheet under 640 px. M0 works on the mock profile store.
import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import { SortableContext, sortableKeyboardCoordinates, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { HobbyPicker } from "@/components/HobbyPicker";
import { useCategories } from "@/lib/categories";
import { PROFILE_CAP, useProfile } from "@/lib/profile-store";
import { HobbyRow } from "./HobbyRow";

export function HobbyDrawer({ open, onClose, addCap }: { open: boolean; onClose: () => void; addCap?: number }) {
  const { hobbies, add, move } = useProfile();
  const categories = useCategories();
  const [adding, setAdding] = useState(false);
  const [notice, setNotice] = useState("");
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(null);
  const cap = addCap ?? PROFILE_CAP;

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  useEffect(() => {
    if (!open) return;
    opener.current = document.activeElement;
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "Tab" && panel.current) {
        const f = panel.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), input, [tabindex]:not([tabindex="-1"])',
        );
        const first = f[0];
        const last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last?.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      (opener.current as HTMLElement | null)?.focus?.();
    };
  }, [open, onClose]);

  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over || active.id === over.id) return;
    const from = hobbies.findIndex((h) => h.id === active.id);
    const to = hobbies.findIndex((h) => h.id === over.id);
    move(from, to); // M2: each adjacent swap becomes a pairwise choice (FR-INT-8)
  };

  // Portal to <body>: the sticky header uses backdrop-filter, which would otherwise become
  // the containing block for this fixed overlay and push the mobile sheet off-screen.
  const mounted = useSyncExternalStore(noopSubscribe, () => true, () => false);
  if (!mounted) return null;

  return createPortal(
    <AnimatePresence>
      {open ? (
        <div className="fixed inset-0 z-40">
          <motion.div
            className="absolute inset-0 bg-ink-900/40"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            aria-hidden="true"
          />
          <motion.div
            ref={panel}
            role="dialog"
            aria-modal="true"
            aria-labelledby="hobby-drawer-title"
            tabIndex={-1}
            data-testid="hobby-drawer"
            initial={{ y: 40, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 40, opacity: 0 }}
            transition={{ duration: 0.18 }}
            className="absolute inset-x-0 bottom-0 max-h-[85vh] overflow-y-auto rounded-t-2xl bg-white p-5 shadow-xl sm:inset-y-0 sm:left-auto sm:right-0 sm:max-h-none sm:w-[26rem] sm:rounded-none sm:rounded-l-2xl"
          >
            <div className="flex items-center justify-between">
              <h2 id="hobby-drawer-title" className="text-lg font-bold">
                Your hobbies
              </h2>
              <button type="button" onClick={onClose} className="rounded-full px-3 py-1 text-sm text-ink-700 hover:bg-ink-100">
                Close
              </button>
            </div>
            <p className="mt-1 text-sm text-ink-600">
              {hobbies.length} of {cap}. Drag to reorder; the order tells SyncBud which you prefer.
            </p>

            {hobbies.length === 0 ? (
              <p className="mt-6 rounded-xl bg-ink-50 p-4 text-sm text-ink-700">No hobbies yet. Add one below.</p>
            ) : (
              <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
                <SortableContext items={hobbies.map((h) => h.id)} strategy={verticalListSortingStrategy}>
                  <ul className="mt-4 space-y-2" aria-label="Hobbies, in order of preference">
                    {hobbies.map((h, i) => (
                      <HobbyRow key={h.id} hobby={h} index={i} total={hobbies.length} />
                    ))}
                  </ul>
                </SortableContext>
              </DndContext>
            )}

            <div className="mt-6 border-t border-ink-100 pt-4">
              {!adding ? (
                <button
                  type="button"
                  onClick={() => setAdding(true)}
                  disabled={hobbies.length >= cap}
                  className="w-full rounded-xl border-2 border-dashed border-brand-600 py-3 font-semibold text-brand-700 disabled:border-ink-300 disabled:text-ink-600"
                >
                  {hobbies.length >= cap ? `Hobby limit reached (${cap})` : "Add a hobby"}
                </button>
              ) : categories ? (
                <HobbyPicker
                  categories={categories}
                  chosen={hobbies.map((h) => h.label)}
                  disabled={hobbies.length >= cap}
                  onPick={(p) => {
                    const res = add(
                      { label: p.label, path: [p.categoryLabel, p.label], status: p.seed ? "ready" : "resolving", source: "drawer" },
                      cap,
                    );
                    setNotice(res.ok ? `Added ${p.label}.` : res.reason);
                  }}
                />
              ) : (
                <p className="text-sm text-ink-600">Loading suggestions…</p>
              )}
              <p role="status" aria-live="polite" className="mt-2 text-sm text-ink-700">
                {notice}
              </p>
            </div>
          </motion.div>
        </div>
      ) : null}
    </AnimatePresence>,
    document.body,
  );
}

const noopSubscribe = () => () => {};
