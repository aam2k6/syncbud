import { describe, expect, it } from "vitest";
import { SAVED_TTL_MS, canAdvance, canSkip, flowReducer, initialFlow, readSaved, saveFlow, type FlowState } from "@/onboarding/flow";

const go = (s: FlowState, type: "next" | "skip", hobbyCount: number, now = 1000) =>
  flowReducer(s, { type, now, hobbyCount });

describe("FR-HOB-1 onboarding flow", () => {
  it("has exactly five steps in order", () => {
    let s = initialFlow(0);
    const seen = [s.step];
    for (let i = 0; i < 4; i++) {
      s = go(s, "next", 2);
      seen.push(s.step);
    }
    expect(seen).toEqual(["aim", "categories", "favourites", "versus", "preview"]);
  });

  it("lets every step be skipped except choosing a hobby", () => {
    expect(["aim", "categories", "versus", "preview"].map((x) => canSkip(x as never))).toEqual([true, true, true, true]);
    expect(canSkip("favourites")).toBe(false);
    const fav = { ...initialFlow(0), step: "favourites" as const };
    expect(go(fav, "skip", 0).step).toBe("favourites");
  });

  it("needs a hobby or Teach me plain to leave Favourites", () => {
    const fav = { ...initialFlow(0), step: "favourites" as const };
    expect(canAdvance(fav, 0)).toBe(false);
    expect(go(fav, "next", 0).step).toBe("favourites");
    expect(go(fav, "next", 1).step).toBe("preview"); // one hobby: no versus
    const plain = flowReducer(fav, { type: "setTeachPlain", value: true });
    expect(go(plain, "next", 0).step).toBe("preview");
  });

  it("goes to Versus only with two or more hobbies, also when going back", () => {
    const fav = { ...initialFlow(0), step: "favourites" as const };
    expect(go(fav, "next", 2).step).toBe("versus");
    const preview = { ...initialFlow(0), step: "preview" as const };
    expect(flowReducer(preview, { type: "back", now: 1, hobbyCount: 1 }).step).toBe("favourites");
    expect(flowReducer(preview, { type: "back", now: 1, hobbyCount: 3 }).step).toBe("versus");
  });

  it("records step timings and skipped steps", () => {
    const s = go(initialFlow(0), "skip", 0, 2500);
    expect(s.timings.aim).toBe(2500);
    expect(s.skipped).toEqual(["aim"]);
  });

  it("caps categories at five", () => {
    let s = initialFlow(0);
    for (const id of ["a", "b", "c", "d", "e", "f"]) s = flowReducer(s, { type: "toggleCategory", id });
    expect(s.categories).toEqual(["a", "b", "c", "d", "e"]);
    s = flowReducer(s, { type: "toggleCategory", id: "a" });
    expect(s.categories).toEqual(["b", "c", "d", "e"]);
  });
});

describe("D-068 the flow survives a sign-in round trip", () => {
  it("restores step, aim and picks; counts time before leaving, not time away", () => {
    let s = initialFlow(0);
    s = flowReducer(s, { type: "setAim", aim: "Bayes" });
    s = flowReducer(s, { type: "next", now: 5000, hobbyCount: 0 });
    const saved = saveFlow(s, 8000, 1_000_000);
    const back = readSaved(JSON.stringify(saved), 1_000_000 + 60_000);
    expect(back).not.toBeNull();
    const r = flowReducer(initialFlow(0), {
      type: "restore",
      saved: back!,
      now: 100,
    });
    expect(r.step).toBe("categories");
    expect(r.aim).toBe("Bayes");
    expect(r.timings).toEqual({ aim: 5000, categories: 3000 });
    expect(r.enteredAt).toBe(100);
  });

  it("ignores stale or malformed saves", () => {
    const saved = saveFlow(initialFlow(0), 0, 0);
    expect(readSaved(JSON.stringify(saved), SAVED_TTL_MS + 1)).toBeNull();
    expect(readSaved("{not json", 0)).toBeNull();
    expect(
      readSaved(
        JSON.stringify({ ...saved, state: { ...saved.state, step: "hack" } }),
        0,
      ),
    ).toBeNull();
    expect(readSaved(null, 0)).toBeNull();
  });
});
