"use client";

import Link from "next/link";
import { useState } from "react";
import { HobbyDrawer } from "@/hobby-drawer/HobbyDrawer";

/** Shared header. FR-PROF-1: the hobby drawer button is in the header of every screen. */
export function Header({ addCap }: { addCap?: number }) {
  const [open, setOpen] = useState(false);
  return (
    <header className="sticky top-0 z-30 border-b border-ink-100 bg-white/90 backdrop-blur">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-3">
        <Link href="/" className="text-lg font-bold tracking-tight text-ink-900">
          SyncBud
        </Link>
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-haspopup="dialog"
          className="rounded-full bg-brand-600 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-700"
        >
          + Add / Edit Hobbies
        </button>
      </div>
      <HobbyDrawer open={open} onClose={() => setOpen(false)} addCap={addCap} />
    </header>
  );
}
