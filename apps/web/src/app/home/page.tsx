"use client";

import Link from "next/link";
import { Header } from "@/components/Header";
import { StatusChip } from "@/components/StatusChip";
import { useProfile } from "@/lib/profile-store";
import { useSessionStream } from "@/lib/stream";

export default function HomePage() {
  const { hobbies } = useProfile();
  const stream = useSessionStream();
  return (
    <>
      <Header />
      <main className="mx-auto grid max-w-5xl gap-6 px-4 py-8 md:grid-cols-3">
        <h1 className="sr-only">Home</h1>
        <section className="rounded-2xl bg-white p-5 shadow-sm md:col-span-2" aria-labelledby="aims-h">
          <h2 id="aims-h" className="text-lg font-bold">
            Your aims
          </h2>
          <p className="mt-2 text-sm text-ink-600">No aims yet. Adding aims arrives in M1.</p>
          <div className="mt-4 grid h-48 place-items-center rounded-xl border-2 border-dashed border-ink-300 text-sm text-ink-600" aria-label="Concept map (empty)">
            Your concept map will appear here.
          </div>
        </section>
        <section className="rounded-2xl bg-white p-5 shadow-sm" aria-labelledby="hobbies-h">
          <h2 id="hobbies-h" className="text-lg font-bold">
            Your hobbies
          </h2>
          {hobbies.length === 0 ? (
            <p className="mt-2 text-sm text-ink-600">Learning plain. Add hobbies any time.</p>
          ) : (
            <ul className="mt-3 space-y-2" data-testid="home-hobbies">
              {hobbies.map((h) => (
                <li key={h.id} className="flex items-center justify-between gap-2 text-sm">
                  <span>{h.label}</span>
                  <StatusChip status={h.status} />
                </li>
              ))}
            </ul>
          )}
        </section>
        <p className="text-xs text-ink-600 md:col-span-3" role="status" data-testid="stream-status">
          Live updates: {stream}
          {" · "}
          <Link href="/dev/a2ui" className="underline">
            A2UI renderer demo
          </Link>
        </p>
      </main>
    </>
  );
}
