"use client";

import Link from "next/link";
import { useState } from "react";
import { button } from "@/design/ui";
import { HobbyDrawer } from "@/hobby-drawer/HobbyDrawer";

/** Shared header. FR-PROF-1: the hobby drawer button is in the header of every screen. */
export function Header({ addCap }: { addCap?: number }) {
  const [open, setOpen] = useState(false);
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-canvas/90 backdrop-blur">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-3">
        <Link href="/" className="flex items-center gap-2.5 font-display text-xl font-extrabold tracking-tight text-fg">
          {/* The mark: two cards on a stack (DESIGN.md). */}
          <span aria-hidden="true" className="relative inline-block size-6">
            <span className="absolute inset-0 translate-x-1 translate-y-1 rounded-md border-2 border-edge bg-reward" />
            <span className="absolute inset-0 rounded-md border-2 border-edge bg-primary" />
          </span>
          SyncBud
        </Link>
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-haspopup="dialog"
          className={`${button.primary} min-h-10 px-4 text-sm`}
        >
          + Add / Edit Hobbies
        </button>
      </div>
      <HobbyDrawer open={open} onClose={() => setOpen(false)} addCap={addCap} />
    </header>
  );
}
