"use client";

import type { ConceptViewType, KernelVerdictType } from "@syncbud/schemas";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { A2uiView } from "@/a2ui/A2uiView";
import type { LearningAction } from "@/a2ui/adapter";
import { Header } from "@/components/Header";
import { ApiError, postAction, startConcept } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function ConceptPage() {
  const { conceptId } = useParams<{ conceptId: string }>();
  const { session } = useSession();
  const [view, setView] = useState<ConceptViewType | null>(null);
  const [verdict, setVerdict] = useState<KernelVerdictType | null>(null);
  const [error, setError] = useState("");
  const [preparing, setPreparing] = useState(false);
  const [busy, setBusy] = useState(false);
  const token = session.status === "ready" ? session.token : null;

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    startConcept(token, conceptId)
      .then((v) => !cancelled && setView(v))
      .catch((err: unknown) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 409) setPreparing(true); // D-036
        else setError(err instanceof ApiError ? err.message : "This concept could not be loaded.");
      });
    return () => {
      cancelled = true;
    };
  }, [token, conceptId]);

  const onAction = useCallback(
    async (a: LearningAction) => {
      if (!token || !view || busy) return;
      if (a.name !== "submit_answer" && a.name !== "skip") return;
      setBusy(true);
      setError("");
      try {
        const res = await postAction(token, {
          surface_id: a.surfaceId,
          component_id: a.componentId,
          name: a.name,
          item_id: String(a.context.item_id ?? ""),
          answer: String(a.context.answer ?? "").slice(0, 500),
        });
        setVerdict(res.verdict);
        setView(res.concept);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Could not check that answer. Please try again.");
      } finally {
        setBusy(false);
      }
    },
    [token, view, busy],
  );

  const pct = view ? Math.round(view.score * 100) : 0;
  return (
    <>
      <Header />
      <main className="mx-auto max-w-3xl space-y-5 px-4 py-8">
        {view ? (
          <Link href={`/aims/${view.aim_id}`} className="text-sm text-ink-600 underline">
            ← Concept map
          </Link>
        ) : null}
        {!view ? (
          <p role="alert" className="text-sm text-bad-700">
            {error}
          </p>
        ) : null}
        {preparing ? (
          <section className="rounded-2xl bg-warn-50 p-5 text-warn-700" role="status" data-testid="concept-preparing">
            <p className="font-semibold">Still being prepared</p>
            <p className="mt-1">The lesson and questions for this concept are still being written and checked. Try another concept for now.</p>
            <Link href="/home" className="mt-3 inline-block underline">
              ← All aims
            </Link>
          </section>
        ) : null}
        {view ? (
          <>
            <section className="rounded-2xl bg-white p-5 shadow-sm" aria-labelledby="concept-h" data-testid="teach-card">
              <div className="flex items-start justify-between gap-3">
                <h1 id="concept-h" className="text-2xl font-bold">
                  {view.label}
                </h1>
                <span className="shrink-0 rounded-full bg-ink-100 px-3 py-1 text-xs font-semibold" data-testid="concept-stage">
                  {view.stage === "UNDERSTOOD" ? "Understood" : view.stage === "NEW" ? "New" : "Practising"}
                </span>
              </div>
              {view.summary ? <p className="mt-2 text-ink-700">{view.summary}</p> : null}
              {view.relations.length > 0 ? (
                <>
                  <h2 className="mt-4 text-sm font-bold uppercase tracking-wide text-ink-600">Key ideas</h2>
                  <ul className="mt-1 list-disc space-y-1 pl-5">
                    {view.relations.map((r) => (
                      <li key={r}>{r}</li>
                    ))}
                  </ul>
                </>
              ) : null}
              <div className="mt-4">
                <div className="flex justify-between text-xs text-ink-600">
                  <span>
                    {view.progress.correct} of {view.progress.answered} correct · {Math.min(view.progress.answered, view.progress.total)}/{view.progress.total} to check understanding
                  </span>
                  <span data-testid="concept-score">{pct}%</span>
                </div>
                <div className="mt-1 h-2 overflow-hidden rounded-full bg-ink-100" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Understanding score">
                  <div className="h-full rounded-full bg-ok-700 transition-all" style={{ width: `${pct}%` }} />
                </div>
              </div>
            </section>
            {verdict ? (
              <p className="sr-only" role="status">
                {verdict.correct ? "Correct." : "Not quite."} {verdict.explanation}
              </p>
            ) : null}
            {view.stage === "UNDERSTOOD" ? (
              <section className="rounded-2xl bg-ok-50 p-5 text-ok-700" data-testid="understood">
                <p className="text-lg font-bold">You understand {view.label}.</p>
                <Link href={`/aims/${view.aim_id}`} className="mt-2 inline-block font-semibold underline">
                  Back to the map for the next concept
                </Link>
              </section>
            ) : null}
            <div aria-busy={busy}>
              <A2uiView key={view.surface_id} messages={view.a2ui} onAction={onAction} />
            </div>
            {/* next to the Check button: at the top of the page a phone would not show it (D-103) */}
            <p role="alert" className={error ? "rounded-xl bg-bad-50 px-4 py-3 text-bad-700" : ""} data-testid="answer-error">
              {error}
            </p>
          </>
        ) : !error ? (
          <p className="text-ink-600">Loading…</p>
        ) : null}
      </main>
    </>
  );
}
