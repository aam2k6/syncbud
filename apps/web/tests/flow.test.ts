import { describe, expect, it } from "vitest";
import { canAdvance, canSkip, flowReducer, initialFlow, type FlowState } from "@/onboarding/flow";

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
