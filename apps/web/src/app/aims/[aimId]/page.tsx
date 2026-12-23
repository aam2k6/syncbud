"use client";

import type { AimMapType } from "@syncbud/schemas";
import Link from "next/link";
import { button, pageTitle } from "@/design/ui";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { A2uiView } from "@/a2ui/A2uiView";
import type { LearningAction } from "@/a2ui/adapter";
import { HAS_MAP, STAGE_WORDS, TERMINAL, useCompileProgress } from "@/aims/progress";
import { Header } from "@/components/Header";
import { getAimMap } from "@/lib/api";
import { useSession } from "@/lib/session";

const POLL_MS = 4000; // fallback when the live stream is offline (D-006)

export default function AimPage() {
  const { aimId } = useParams<{ aimId: string }>();
  const router = useRouter();
  const { session } = useSession();
  const { byAim } = useCompileProgress();
  const [map, setMap] = useState<AimMapType | null>(null);
  const [error, setError] = useState("");
  const token = session.status === "ready" ? session.token : null;
  const live = byAim[aimId];
  const status = map?.aim.status ?? "queued";
  const done = TERMINAL.has(status);

  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    getAimMap(token, aimId)
      .then((m) => !cancelled && setMap(m))
      .catch(() => !cancelled && setError("This aim could not be loaded."));
    return () => {
      cancelled = true;
    };
  }, [token, aimId, live?.stage, tick]);

  useEffect(() => {
    if (done) return;
    const t = setInterval(() => setTick((n) => n + 1), POLL_MS);
    return () => clearInterval(t);
  }, [done]);

  const onAction = useCallback(
    (a: LearningAction) => {
      if (a.name !== "open_concept" || !map) return;
      const c = map.concepts.find((x) => x.node_id === a.context.node_id);
      if (c) router.push(`/concepts/${c.concept_id}`);
    },
    [map, router],
  );

  const start = map?.concepts.find((c) => c.concept_id === map.start_concept_id);
  return (
    <>
      <Header />
      <main className="mx-auto max-w-5xl space-y-6 px-4 py-8">
        <Link href="/home" className="text-sm text-fg-muted underline">
          ← All aims
        </Link>
        <h1 className={`mt-2 ${pageTitle}`} data-testid="aim-title">
          {map?.aim.text ?? "Your aim"}
        </h1>
        <p role="alert" className="text-sm text-bad">
          {error}
        </p>
        {!done ? (
          <section className="panel p-5 sm:p-6" aria-live="polite" data-testid="compile-progress">
            <p className="font-semibold">{STAGE_WORDS[live?.stage ?? status] ?? "Compiling"}…</p>
            {/* The stage's own message repeats the stage words: show it only when it adds something. */}
            {!live?.message || live.message.replace(/[.…]+$/, "") !== (STAGE_WORDS[live.stage] ?? "") ? (
              <p className="mt-1 text-sm text-fg-muted">{live?.message ?? "Building your concept map. This can take a few minutes on the free tier."}</p>
            ) : null}
            {live && live.concepts_so_far > 0 ? <p className="mt-1 text-sm text-fg-muted">{live.concepts_so_far} concepts so far</p> : null}
            <div className="mt-3 h-2 overflow-hidden rounded-full bg-sunken">
              <div className="h-full w-1/3 animate-pulse rounded-full bg-primary" />
            </div>
          </section>
        ) : null}
        {done && !HAS_MAP.has(status) ? (
          <section className="rounded-panel bg-warn-soft p-5 text-warn" data-testid="aim-message">
            <p className="font-semibold">{STAGE_WORDS[status]}</p>
            <p className="mt-1">{map?.aim.message}</p>
            <Link href="/home" className="mt-3 inline-block underline">
              Try another aim
            </Link>
          </section>
        ) : null}
        {status === "partial" && map ? (
          <section className="rounded-panel bg-warn-soft p-5 text-warn" role="status" data-testid="aim-partial">
            <p className="font-semibold">{STAGE_WORDS.partial}</p>
            <p className="mt-1">{map.aim.message ?? "Some concepts are still being prepared."}</p>
          </section>
        ) : null}
        {HAS_MAP.has(status) && map ? (
          <>
            {start ? (
              <div className="flex flex-wrap items-center gap-3">
                <Link href={`/concepts/${start.concept_id}`} className={button.primary} data-testid="start-here">
                  Start here: {start.label}
                </Link>
                <span className="text-sm text-fg-muted">or pick any concept on the map.</span>
              </div>
            ) : null}
            <A2uiView key={map.aim.aim_id} messages={map.a2ui} onAction={onAction} />
            {map.sources.length > 0 ? (
              <section className="panel p-5 sm:p-6" aria-labelledby="sources-h">
                <h2 id="sources-h" className="font-bold">
                  Sources
                </h2>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                  {map.sources.map((s) => (
                    <li key={`${s.kind}-${s.title}`}>
                      {s.url ? (
                        <a href={s.url} rel="noopener noreferrer nofollow" target="_blank" className="underline">
                          {s.title}
                        </a>
                      ) : (
                        <span>{s.title} (your notes)</span>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}
          </>
        ) : null}
      </main>
    </>
  );
}
