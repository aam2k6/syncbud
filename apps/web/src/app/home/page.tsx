"use client";

import type { AimSummaryType } from "@syncbud/schemas";
import Link from "next/link";
import { useEffect, useState } from "react";
import { AimCards } from "@/aims/AimCards";
import { AimComposer } from "@/aims/AimComposer";
import { TERMINAL, useCompileProgress } from "@/aims/progress";
import { Header } from "@/components/Header";
import { StatusChip } from "@/components/StatusChip";
import { listAims } from "@/lib/api";
import { useProfile } from "@/lib/profile-store";
import { useSession } from "@/lib/session";

export default function HomePage() {
  const { hobbies } = useProfile();
  const { session } = useSession();
  const { byAim, stream } = useCompileProgress();
  const [aims, setAims] = useState<AimSummaryType[] | null>(null);
  const token = session.status === "ready" ? session.token : null;
  const finished = Object.values(byAim).filter((p) => TERMINAL.has(p.stage)).length;

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    listAims(token)
      .then((r) => !cancelled && setAims(r.aims))
      .catch(() => !cancelled && setAims([]));
    return () => {
      cancelled = true;
    };
  }, [token, finished]);

  return (
    <>
      <Header />
      <main className="mx-auto grid max-w-5xl gap-6 px-4 py-8 md:grid-cols-3">
        <h1 className="sr-only">Home</h1>
        <section className="space-y-4 rounded-2xl bg-surface p-5 shadow-sm md:col-span-2" aria-labelledby="aims-h">
          <h2 id="aims-h" className="text-lg font-bold">
            Your aims
          </h2>
          <AimComposer />
          {aims === null ? <p className="text-sm text-fg-muted">Loading…</p> : <AimCards aims={aims} progress={byAim} />}
        </section>
        <section className="rounded-2xl bg-surface p-5 shadow-sm" aria-labelledby="hobbies-h">
          <h2 id="hobbies-h" className="text-lg font-bold">
            Your hobbies
          </h2>
          {hobbies.length === 0 ? (
            <p className="mt-2 text-sm text-fg-muted">Learning plain. Add hobbies any time.</p>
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
        <p className="text-xs text-fg-muted md:col-span-3" role="status" data-testid="stream-status">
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
