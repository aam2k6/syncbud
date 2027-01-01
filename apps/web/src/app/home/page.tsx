"use client";

import type { AimSummaryType } from "@syncbud/schemas";
import { useEffect, useState } from "react";
import { AimCards } from "@/aims/AimCards";
import { AimComposer } from "@/aims/AimComposer";
import { TERMINAL, useCompileProgress } from "@/aims/progress";
import { Header } from "@/components/Header";
import { StatusChip } from "@/components/StatusChip";
import { useSkin } from "@/design/theme";
import { sectionTitle } from "@/design/ui";
import { listAims } from "@/lib/api";
import { useProfile } from "@/lib/profile-store";
import { useSession } from "@/lib/session";
import type { StreamStatus } from "@/lib/stream";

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
        <section className="space-y-4 panel p-5 sm:p-6 md:col-span-2" aria-labelledby="aims-h">
          <h2 id="aims-h" className={sectionTitle}>
            Your aims
          </h2>
          <AimComposer />
          {aims === null ? <p className="text-sm text-fg-muted">Loading…</p> : <AimCards aims={aims} progress={byAim} />}
        </section>
        <section className="panel p-5 sm:p-6" aria-labelledby="hobbies-h">
          <h2 id="hobbies-h" className={sectionTitle}>
            Your hobbies
          </h2>
          {hobbies.length === 0 ? (
            <p className="mt-2 text-sm text-fg-muted">Learning plain. Add hobbies any time.</p>
          ) : (
            <ol className="mt-4 space-y-3" data-testid="home-hobbies" aria-label="Your hobbies, most preferred first">
              {hobbies.map((h) => (
                <HobbyCard key={h.id} label={h.label} path={h.path} status={h.status} />
              ))}
            </ol>
          )}
        </section>
        <p className="text-xs text-fg-muted md:col-span-3" role="status" data-testid="stream-status" data-stream={stream}>
          {STREAM_WORDS[stream]}
        </p>
      </main>
    </>
  );
}

const STREAM_WORDS: Record<StreamStatus, string> = {
  connecting: "Connecting…",
  live: "This page updates by itself.",
  offline: "Connection lost. Trying again…",
};

/** A hobby on Home: a small card in the hobby's skin (DESIGN.md "Card stack"). */
function HobbyCard({ label, path, status }: { label: string; path: string[]; status: Parameters<typeof StatusChip>[0]["status"] }) {
  const skin = useSkin(label);
  return (
    <li style={skin} className="game-object flex items-center gap-3 overflow-hidden bg-skin-soft py-2.5 pl-0 pr-3 shadow-stack-sm">
      <span aria-hidden="true" className="w-1.5 self-stretch bg-skin" />
      <span className="min-w-0 flex-1">
        <span className="block truncate font-display font-bold">{label}</span>
        <span className="block truncate text-xs text-fg-muted">{path.slice(0, -1).join(" › ") || "Hobby"}</span>
      </span>
      <StatusChip status={status} />
    </li>
  );
}
