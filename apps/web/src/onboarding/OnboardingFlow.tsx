"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { button } from "@/design/ui";
import { createAim, postProgress } from "@/lib/api";
import { useCategories } from "@/lib/categories";
import { useProfile } from "@/lib/profile-store";
import { useSession } from "@/lib/session";
import { STEPS, canAdvance, canSkip, flowReducer, initialFlow, readSaved, saveFlow } from "./flow";

const SAVED_KEY = "syncbud.onboardingFlow";
import { LoadoutBar } from "./LoadoutBar";
import { PreviewStep } from "./PreviewStep";
import { AimStep, CategoriesStep, FavouritesStep } from "./steps";
import { VersusStep } from "./VersusStep";
import { initVersus, nextPair, ranking, recordChoice } from "./versus";

const TITLES = { aim: "Aim", categories: "Categories", favourites: "Favourites", versus: "Versus", preview: "Preview" };

export function OnboardingFlow() {
  const router = useRouter();
  const { session, refresh } = useSession();
  const categories = useCategories();
  const { hobbies, choose: sendChoice } = useProfile();
  const [flow, dispatch] = useReducer(flowReducer, 0, initialFlow);
  const [error, setError] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);

  const ids = useMemo(() => hobbies.map((h) => h.id), [hobbies]);
  const idsKey = ids.join(",");
  // Versus restarts whenever the set of hobbies changes.
  const [versusState, setVersusState] = useState(() => ({ key: "", state: initVersus([]) }));
  const versus = versusState.key === idsKey ? versusState.state : initVersus(ids);
  const choose = (winner: string, loser: string) => {
    setVersusState({ key: idsKey, state: recordChoice(versus, winner, loser) });
    sendChoice(winner, loser); // FR-INT-8: the server refits the weights
  };
  const pair = nextPair(versus, ids);
  const top = hobbies.find((h) => h.id === ranking(versus, ids)[0]) ?? null;

  const now = () => performance.now();
  // D-068: the flow survives the round trip to a sign-in provider (this tab only). The read
  // runs before the first save below, so the saved flow is read before it is overwritten.
  useEffect(() => {
    const saved = readSaved(window.sessionStorage.getItem(SAVED_KEY), Date.now());
    if (saved) dispatch({ type: "restore", saved, now: performance.now() });
  }, []);
  useEffect(() => {
    window.sessionStorage.setItem(SAVED_KEY, JSON.stringify(saveFlow(flow, performance.now(), Date.now())));
  }, [flow]);
  const n = hobbies.length;
  // A step change moves focus to the new heading; on load it stays on the aim field.
  const shownStep = useRef(flow.step);
  useEffect(() => {
    if (flow.step === shownStep.current) return;
    shownStep.current = flow.step;
    // Start each step at the top (the progress bar shows), then focus without scrolling: the
    // heading sits under the sticky header otherwise (design review 2, D-068).
    window.scrollTo({ top: 0 });
    heading.current?.focus({ preventScroll: true });
  }, [flow.step]);

  // Versus ends after 4 rounds or when no pair is left.
  useEffect(() => {
    if (flow.step === "versus" && !pair) dispatch({ type: "next", now: now(), hobbyCount: n });
  }, [flow.step, pair, n]);

  const finish = useCallback(async () => {
    if (session.status !== "ready") return;
    const final = flowReducer(flow, { type: "next", now: now(), hobbyCount: n });
    window.sessionStorage.removeItem(SAVED_KEY);
    const timings = { ...final.timings, preview: Math.round(now() - flow.enteredAt) };
    try {
      await postProgress(session.token, {
        step_timings: timings,
        skipped_steps: flow.skipped,
        hobby_count: n,
        teach_plain: flow.teachPlain && n === 0,
        completed: true,
      });
      await refresh();
      // The Aim step submits for real from M1: compile it and show its progress.
      const aimText = flow.aim.trim();
      if (aimText.length >= 3) {
        const aim = await createAim(session.token, aimText);
        router.push(`/aims/${aim.aim_id}`);
      } else {
        router.push("/home");
      }
    } catch {
      setError("Could not save your progress. Please try again.");
    }
  }, [session, flow, n, refresh, router]);

  const stepIndex = STEPS.indexOf(flow.step);
  return (
    // Room for the fixed loadout tray, whose height it publishes as --tray-h (D-068).
    <div className="mx-auto max-w-5xl px-4 pt-6" style={{ paddingBottom: "calc(var(--tray-h, 10rem) + 1rem)" }}>
      <nav aria-label="Onboarding progress">
        {/* Mobile has no room for the step names under the bar: name the current one above it. */}
        <p aria-hidden="true" className="mb-2 text-sm font-semibold text-fg sm:hidden">
          Step {stepIndex + 1} of {STEPS.length}: {TITLES[flow.step]}
        </p>
        <ol className="flex gap-1.5 sm:gap-2">
          {STEPS.map((s, i) => (
            <li key={s} aria-current={s === flow.step ? "step" : undefined} className="flex-1">
              <span className={`block h-2 rounded-full border ${i <= stepIndex ? "border-primary bg-primary" : "border-line-strong bg-sunken"}`} />
              <span
                className={`mt-1.5 hidden text-xs sm:block ${s === flow.step ? "font-bold text-fg" : "text-fg-muted"}`}
              >
                {i + 1}. {TITLES[s]}
              </span>
            </li>
          ))}
        </ol>
      </nav>
      <h1 ref={heading} tabIndex={-1} className="sr-only">
        Onboarding step {stepIndex + 1} of 5: {TITLES[flow.step]}
      </h1>

      <main className="mt-8" data-testid={`step-${flow.step}`}>
        {flow.step === "aim" ? <AimStep aim={flow.aim} onChange={(aim) => dispatch({ type: "setAim", aim })} /> : null}
        {flow.step === "categories" && categories ? (
          <CategoriesStep categories={categories} selected={flow.categories} onToggle={(id) => dispatch({ type: "toggleCategory", id })} />
        ) : null}
        {flow.step === "favourites" && categories ? (
          <FavouritesStep
            categories={categories}
            selected={flow.categories}
            teachPlain={flow.teachPlain}
            onTeachPlain={(value) => dispatch({ type: "setTeachPlain", value })}
          />
        ) : null}
        {flow.step === "versus" && pair ? (
          <VersusStep
            pair={[hobbies.find((h) => h.id === pair[0])!, hobbies.find((h) => h.id === pair[1])!]}
            round={versus.rounds + 1}
            onChoose={(w, l) => choose(w.id, l.id)}
          />
        ) : null}
        {flow.step === "preview" ? <PreviewStep top={top} aim={flow.aim} teachPlain={flow.teachPlain && n === 0} /> : null}
        {!categories && (flow.step === "categories" || flow.step === "favourites") ? <p>Loading…</p> : null}
      </main>

      {/* Mobile: the step's actions stay pinned just above the tray, so Next and Start are always
          reachable. From sm they sit in the flow: pinned there, they covered chips (axe target
          size), and the e2e check shows the primary action is reachable without it (D-068). */}
      <div
        className="sticky z-10 -mx-4 mt-8 flex flex-wrap items-center gap-3 border-t border-line bg-canvas/95 px-4 py-3 sm:static sm:mx-0 sm:border-0 sm:bg-transparent sm:px-0 sm:py-0"
        style={{ bottom: "var(--tray-h, 0px)" }}
        data-testid="step-actions"
      >
        {stepIndex > 0 ? (
          <button type="button" className={button.secondary} onClick={() => dispatch({ type: "back", now: now(), hobbyCount: n })}>
            Back
          </button>
        ) : null}
        <div className="flex-1" />
        {canSkip(flow.step) && flow.step !== "preview" ? (
          <button type="button" className={`${button.quiet} min-h-11 px-3`} onClick={() => dispatch({ type: "skip", now: now(), hobbyCount: n })}>
            {flow.step === "aim" ? "Decide later" : "Skip"}
          </button>
        ) : null}
        {flow.step === "preview" ? (
          <button type="button" className={`${button.primary} px-8`} onClick={finish} disabled={session.status !== "ready"}>
            Start
          </button>
        ) : flow.step !== "versus" ? (
          <button
            type="button"
            className={`${button.primary} px-8`}
            disabled={!canAdvance(flow, n)}
            onClick={() => dispatch({ type: "next", now: now(), hobbyCount: n })}
          >
            Next
          </button>
        ) : null}
      </div>
      {flow.step === "favourites" && !canAdvance(flow, n) ? (
        <p className="mt-2 text-right text-sm text-fg-muted">Pick at least one hobby, or choose “Teach me plain”.</p>
      ) : null}
      <p role="alert" className="mt-2 text-sm text-bad">
        {error}
      </p>
      <LoadoutBar />
    </div>
  );
}
