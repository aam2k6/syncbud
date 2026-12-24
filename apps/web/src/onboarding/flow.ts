// Onboarding step machine (SRS 4.2, FR-HOB-1). Pure, so it is unit-tested directly.

export const STEPS = ["aim", "categories", "favourites", "versus", "preview"] as const;
export type Step = (typeof STEPS)[number];
export const MAX_CATEGORIES = 5;

export interface FlowState {
  step: Step;
  aim: string;
  categories: string[];
  teachPlain: boolean;
  skipped: Step[];
  timings: Partial<Record<Step, number>>;
  enteredAt: number;
}

export type FlowAction =
  | { type: "setAim"; aim: string }
  | { type: "toggleCategory"; id: string }
  | { type: "setTeachPlain"; value: boolean }
  | { type: "next"; now: number; hobbyCount: number }
  | { type: "skip"; now: number; hobbyCount: number }
  | { type: "back"; now: number; hobbyCount: number }
  | { type: "restore"; saved: SavedFlow; now: number };

/** The flow kept in sessionStorage while the learner signs in elsewhere (D-068). */
export interface SavedFlow {
  state: Omit<FlowState, "enteredAt">;
  spentInStep: number;
  savedAt: number; // Date.now()
}
export const SAVED_TTL_MS = 30 * 60 * 1000;

export function saveFlow(state: FlowState, now: number, wallNow: number): SavedFlow {
  const { enteredAt, ...rest } = state;
  return { state: rest, spentInStep: Math.max(0, Math.round(now - enteredAt)), savedAt: wallNow };
}

/** A saved flow is used only if it is fresh and well-formed; anything else starts over. */
export function readSaved(raw: string | null, wallNow: number): SavedFlow | null {
  if (!raw) return null;
  try {
    const saved = JSON.parse(raw) as SavedFlow;
    const ok =
      wallNow - saved.savedAt < SAVED_TTL_MS &&
      (STEPS as readonly string[]).includes(saved.state.step) &&
      typeof saved.state.aim === "string" &&
      Array.isArray(saved.state.categories);
    return ok ? saved : null;
  } catch {
    return null;
  }
}

export const initialFlow = (now: number): FlowState => ({
  step: "aim",
  aim: "",
  categories: [],
  teachPlain: false,
  skipped: [],
  timings: {},
  enteredAt: now,
});

/** FR-HOB-1: every step can be skipped except choosing a hobby ("Teach me plain" counts). */
export function canSkip(step: Step): boolean {
  return step !== "favourites";
}

export function canAdvance(state: FlowState, hobbyCount: number): boolean {
  if (state.step === "favourites") return hobbyCount > 0 || state.teachPlain;
  return true;
}

/** Versus needs at least two hobbies; otherwise it is passed over. */
function following(step: Step, hobbyCount: number): Step {
  const i = STEPS.indexOf(step);
  const next = STEPS[Math.min(i + 1, STEPS.length - 1)]!;
  return next === "versus" && hobbyCount < 2 ? "preview" : next;
}

function leave(state: FlowState, now: number, to: Step, skipped: boolean): FlowState {
  const spent = Math.max(0, Math.round(now - state.enteredAt));
  return {
    ...state,
    step: to,
    enteredAt: now,
    timings: { ...state.timings, [state.step]: (state.timings[state.step] ?? 0) + spent },
    skipped: skipped && !state.skipped.includes(state.step) ? [...state.skipped, state.step] : state.skipped,
  };
}

export function flowReducer(state: FlowState, action: FlowAction): FlowState {
  switch (action.type) {
    case "restore": {
      // time spent before leaving counts; the time away (at the sign-in provider) does not
      const { state: saved, spentInStep } = action.saved;
      const timings = { ...saved.timings, [saved.step]: (saved.timings[saved.step] ?? 0) + spentInStep };
      return { ...saved, timings, enteredAt: action.now };
    }
    case "setAim":
      return { ...state, aim: action.aim.slice(0, 500) };
    case "toggleCategory": {
      const has = state.categories.includes(action.id);
      if (!has && state.categories.length >= MAX_CATEGORIES) return state;
      return {
        ...state,
        categories: has ? state.categories.filter((c) => c !== action.id) : [...state.categories, action.id],
      };
    }
    case "setTeachPlain":
      return { ...state, teachPlain: action.value };
    case "next":
      if (state.step === "preview" || !canAdvance(state, action.hobbyCount)) return state;
      return leave(state, action.now, following(state.step, action.hobbyCount), false);
    case "skip":
      if (!canSkip(state.step) || state.step === "preview") return state;
      return leave(state, action.now, following(state.step, action.hobbyCount), true);
    case "back": {
      const i = STEPS.indexOf(state.step);
      if (i === 0) return state;
      const prev = STEPS[i - 1]!;
      const to = prev === "versus" && action.hobbyCount < 2 ? "favourites" : prev;
      return leave(state, action.now, to, false);
    }
  }
}
