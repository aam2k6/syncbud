"use client";

import type { ConceptViewType, KernelVerdictType } from "@syncbud/schemas";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { A2uiView } from "@/a2ui/A2uiView";
import type { LearningAction } from "@/a2ui/adapter";
import { Header } from "@/components/Header";
import { button, pageTitle } from "@/design/ui";
import { ApiError, postAction, startConcept } from "@/lib/api";
import { useSession } from "@/lib/session";

type ActionName = Parameters<typeof postAction>[1]["name"];
const ACTIONS = new Set<string>([
  "submit_answer", "skip", "predict", "show_me", "let_me_try", "another_example", "open_example",
] satisfies ActionName[]);
const STAGE = { NEW: "New", TEACH: "Learning", TRANSFER: "Practising", UNDERSTOOD: "Understood" } as const;

export default function ConceptPage() {
  const { conceptId } = useParams<{ conceptId: string }>();
  const { session } = useSession();
  const [view, setView] = useState<ConceptViewType | null>(null);
  const [verdict, setVerdict] = useState<KernelVerdictType | null>(null);
  const [error, setError] = useState("");
  const [preparing, setPreparing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const stageRef = useRef<HTMLDivElement>(null);
  const errorRef = useRef<HTMLParagraphElement>(null);
  const noteRef = useRef<HTMLParagraphElement>(null);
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

  // A hint the learner cannot see does not help: bring it on screen, wherever the page stands.
  useEffect(() => {
    if (error) errorRef.current?.scrollIntoView?.({ block: "nearest" });
    else if (note) noteRef.current?.scrollIntoView?.({ block: "center" });
  }, [error, note]);

  // After a prediction the example is drawn again: go to its result, not back to the page top.
  const predicted = useRef(false);
  useEffect(() => {
    if (!predicted.current) return;
    predicted.current = false;
    let tries = 0;
    let frame = 0;
    const look = () => {
      // the renderer draws a surface one or two frames after its messages arrive
      const results = document.querySelectorAll<HTMLElement>("[data-testid=prediction-result]");
      const last = results[results.length - 1];
      if (last) last.focus();
      else if (++tries < 30) frame = requestAnimationFrame(look);
    };
    frame = requestAnimationFrame(look);
    return () => cancelAnimationFrame(frame);
  }, [view]);

  const onAction = useCallback(
    async (a: LearningAction) => {
      if (!token || !view || busy) return;
      if (!ACTIONS.has(a.name)) return;
      setBusy(true);
      setError("");
      setNote("");
      try {
        const res = await postAction(token, {
          surface_id: a.surfaceId,
          component_id: a.componentId,
          name: a.name as ActionName,
          item_id: String(a.context.item_id ?? ""),
          answer: String(a.context.answer ?? "").slice(0, 500),
        });
        const step = a.name === "predict" || a.name === "show_me";
        predicted.current = step;
        // after "Show me" the focus lands on the answer itself: nothing was right or wrong
        setVerdict(a.name === "show_me" ? null : res.verdict);
        if (step && !res.verdict) setNote("That step was already answered. This is where you are now.");
        if (a.name === "another_example" && res.concept.surface_id === view.surface_id)
          setNote("There is no other example for this one. Go on to the questions when you like.");
        setView(res.concept);
        // the pressed button is gone: go to the top of what replaced it
        if (["let_me_try", "another_example", "open_example"].includes(a.name)) stageRef.current?.focus();
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Could not check that answer. Please try again.");
      } finally {
        setBusy(false);
      }
    },
    [token, view, busy],
  );

  const teach = view?.teach ?? null;
  const teachAction = (name: ActionName) =>
    void onAction({ name, surfaceId: view!.surface_id, componentId: "root", context: { item_id: teach!.lesson_id } });
  const pct = view ? Math.round(view.score * 100) : 0;
  return (
    <>
      <Header />
      <main className="mx-auto max-w-3xl space-y-5 px-4 py-8">
        {view ? (
          <Link href={`/aims/${view.aim_id}`} className="text-sm text-fg-muted underline">
            ← Concept map
          </Link>
        ) : null}
        {!view ? (
          <p role="alert" className="text-sm text-bad">
            {error}
          </p>
        ) : null}
        {preparing ? (
          <section className="rounded-2xl bg-warn-soft p-5 text-warn" role="status" data-testid="concept-preparing">
            <p className="font-semibold">Still being prepared</p>
            <p className="mt-1">The lesson and questions for this concept are still being written and checked. Try another concept for now.</p>
            <Link href="/home" className="mt-3 inline-block underline">
              ← All aims
            </Link>
          </section>
        ) : null}
        {view ? (
          <>
            <section className="panel p-5 sm:p-6" aria-labelledby="concept-h" data-testid="teach-card">
              <div className="flex items-start justify-between gap-3">
                <h1 id="concept-h" className={pageTitle}>
                  {view.label}
                </h1>
                <span className="shrink-0 rounded-full bg-sunken px-3 py-1 text-xs font-semibold" data-testid="concept-stage">
                  {STAGE[view.stage]}
                </span>
              </div>
              {view.summary ? <p className="mt-2 text-fg">{view.summary}</p> : null}
              {view.relations.length > 0 ? (
                <>
                  <h2 className="mt-4 text-sm font-bold uppercase tracking-wide text-fg-muted">Key ideas</h2>
                  <ul className="mt-1 list-disc space-y-1 pl-5">
                    {view.relations.map((r) => (
                      <li key={r}>{r}</li>
                    ))}
                  </ul>
                </>
              ) : null}
              {teach && view.stage === "TEACH" ? (
                <p className="mt-4 text-sm text-fg-muted">
                  Follow the example below and predict two steps.{" "}
                  <button type="button" className={button.quiet} disabled={busy} onClick={() => teachAction("let_me_try")}>
                    Skip to the questions
                  </button>
                </p>
              ) : (
                <div className="mt-4">
                  <div className="flex justify-between text-xs text-fg-muted">
                    <span>
                      {view.progress.correct} of {view.progress.answered} correct · {Math.min(view.progress.answered, view.progress.total)}/{view.progress.total} to check understanding
                    </span>
                    <span data-testid="concept-score">{pct}%</span>
                  </div>
                  <div className="mt-1 h-2 overflow-hidden rounded-full bg-sunken" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Understanding score">
                    <div className="h-full rounded-full bg-ok transition-all" style={{ width: `${pct}%` }} />
                  </div>
                </div>
              )}
              {teach && view.stage === "TRANSFER" ? (
                <button type="button" className={`${button.quiet} mt-3 text-sm`} disabled={busy} onClick={() => teachAction("open_example")}>
                  See the example again
                </button>
              ) : null}
            </section>
            {verdict ? (
              <p className="sr-only" role="status">
                {verdict.correct ? "Correct." : "Not quite."} {verdict.explanation}
              </p>
            ) : null}
            {view.stage === "UNDERSTOOD" ? (
              <section className="rounded-panel bg-ok-soft p-5 text-ok" data-testid="understood">
                <p className="text-lg font-bold">You understand {view.label}.</p>
                <Link href={`/aims/${view.aim_id}`} className="mt-2 inline-block font-semibold underline">
                  Back to the map for the next concept
                </Link>
              </section>
            ) : null}
            <p ref={noteRef} role="status" className={note ? "rounded-xl bg-sunken px-4 py-3" : ""} data-testid="lesson-note">
              {note}
            </p>
            <div aria-busy={busy} ref={stageRef} tabIndex={-1} role="group" aria-label={view.stage === "TEACH" ? "Example" : "Question"} className="scroll-mt-20 outline-none">
              <A2uiView key={view.surface_id} messages={view.a2ui} onAction={onAction} />
            </div>
            {teach?.done && view.stage === "TEACH" ? (
              <section className="panel p-5" aria-label="What next" data-testid="teach-next">
                <p className="font-semibold">
                  {teach.ready || !teach.more ? "Your turn: a few questions of this kind." : "One more example may help before the questions."}
                </p>
                <div className="mt-3 flex flex-wrap gap-3">
                  {/* the advised one is first on screen and for the keyboard alike */}
                  {(teach.ready || !teach.more
                    ? (["let_me_try", "another_example"] as const)
                    : (["another_example", "let_me_try"] as const)
                  )
                    .filter((name) => name === "let_me_try" || teach.more)
                    .map((name, k) => (
                      <button key={name} type="button" className={k === 0 ? button.primary : button.secondary} disabled={busy} onClick={() => teachAction(name)}>
                        {name === "let_me_try" ? "Let me try" : "Another example"}
                      </button>
                    ))}
                </div>
              </section>
            ) : null}
            {/* next to the Check button: at the top of the page a phone would not show it (D-103) */}
            <p ref={errorRef} role="alert" className={error ? "rounded-xl bg-bad-soft px-4 py-3 text-bad" : ""} data-testid="answer-error">
              {error}
            </p>
          </>
        ) : !error ? (
          <p className="text-fg-muted">Loading…</p>
        ) : null}
      </main>
    </>
  );
}
