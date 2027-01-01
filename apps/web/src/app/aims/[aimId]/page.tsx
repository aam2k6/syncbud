"use client";

import type { AimMapType } from "@syncbud/schemas";
import Link from "next/link";
import { button, pageTitle } from "@/design/ui";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { A2uiView } from "@/a2ui/A2uiView";
import type { LearningAction } from "@/a2ui/adapter";
import { CompileSteps, SkeletonMap } from "@/aims/CompileSteps";
import { HAS_MAP, STAGE_WORDS, TERMINAL, useCompileProgress } from "@/aims/progress";
import { Header } from "@/components/Header";
import { getAimMap } from "@/lib/api";
import { useSession } from "@/lib/session";

const POLL_MS = 4000; // fallback when the live stream is offline (D-006)
const PARTIAL_POLL_MS = 15000; // D-036: a partial map refreshes while concepts are filled in

export default function AimPage() {
  const { aimId } = useParams<{ aimId: string }>();
  const router = useRouter();
  const { session } = useSession();
  const { byAim } = useCompileProgress();
  const [map, setMap] = useState<AimMapType | null>(null);
  const [error, setError] = useState("");
  const [tapped, setTapped] = useState(""); // a concept tapped while it was being prepared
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
    if (done && status !== "partial") return;
    const t = setInterval(() => setTick((n) => n + 1), done ? PARTIAL_POLL_MS : POLL_MS);
    return () => clearInterval(t);
  }, [done, status]);

  const onAction = useCallback(
    (a: LearningAction) => {
      if (a.name !== "open_concept" || !map) return;
      const c = map.concepts.find((x) => x.node_id === a.context.node_id);
      if (c?.state === "preparing") setTapped(c.node_id);
      else if (c) router.push(`/concepts/${c.concept_id}`);
    },
    [map, router],
  );

  // gone by itself once that concept is ready
  const waiting = map?.concepts.find((c) => c.node_id === tapped && c.state === "preparing");
  const shown = Boolean(waiting);
  useEffect(() => {
    if (!shown) return;
    const root = document.documentElement; // a focused control scrolls clear of the notice
    root.style.scrollPaddingBottom = "8rem";
    return () => void root.style.removeProperty("scroll-padding-bottom");
  }, [shown]);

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
          <section className="panel grid gap-6 p-5 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] sm:p-6" data-testid="compile-progress">
            {/* One status line for screen readers; the checklist carries the detail. */}
            <p className="sr-only" aria-live="polite">
              {STAGE_WORDS[live?.stage ?? status] ?? "Building your concept map"}
            </p>
            <CompileSteps stage={live?.stage ?? status} conceptsSoFar={live?.concepts_so_far ?? 0} />
            <div className="flex flex-col items-center justify-center gap-2 rounded-game border-2 border-dashed border-line-strong bg-canvas p-4">
              <SkeletonMap found={live?.concepts_so_far ?? 0} />
              <p className="text-sm text-fg-muted">Your map appears here when it is ready.</p>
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
            <p className="mt-1 text-sm">You can start the other concepts now; this page updates when the rest are ready.</p>
          </section>
        ) : null}
        {HAS_MAP.has(status) && map ? (
          <>
            {start ? (
              <div className="flex flex-wrap items-center gap-3">
                <Link href={`/concepts/${start.concept_id}`} className={button.primary} data-testid="start-here">
                  Start here: {start.label}
                </Link>
                <span className="text-sm text-fg-muted">or pick another concept that is open.</span>
              </div>
            ) : null}
            <A2uiView key={map.aim.aim_id} messages={map.a2ui} onAction={onAction} />
            {/* stays in view at the bottom: the tapped concept can be far below the top (D-036) */}
            <div role="status" className="sticky bottom-4 z-10">
              {waiting ? (
                <div className="flex items-center justify-between gap-3 rounded-panel border border-line-strong bg-warn-soft p-4 text-warn">
                  <p className="font-semibold" data-testid="preparing-notice">
                    {waiting.label} is still being prepared. Pick another concept for now.
                  </p>
                  <button type="button" className={button.secondary} onClick={() => setTapped("")}>
                    OK
                  </button>
                </div>
              ) : null}
            </div>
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
