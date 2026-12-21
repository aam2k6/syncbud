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
  | { type: "back"; now: number; hobbyCount: number };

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
