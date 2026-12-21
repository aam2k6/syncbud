import { describe, expect, it } from "vitest";
import { MAX_ROUNDS, initVersus, nextPair, pairKey, recordChoice } from "@/onboarding/versus";

describe("FR-HOB-6 versus pairs", () => {
  it("never asks with fewer than two hobbies", () => {
    expect(nextPair(initVersus(["a"]), ["a"])).toBeNull();
  });

  it("picks the closest scores and never repeats a pair", () => {
    const ids = ["a", "b", "c"];
    let s = initVersus(ids);
    const asked = new Set<string>();
    for (let i = 0; i < 3; i++) {
      const p = nextPair(s, ids)!;
      expect(asked.has(pairKey(...p))).toBe(false);
      asked.add(pairKey(...p));
      s = recordChoice(s, p[0], p[1]);
    }
    expect(nextPair(s, ids)).toBeNull(); // all 3 pairs asked
  });

  it("prefers the closest pair", () => {
    const ids = ["a", "b", "c"];
    const s = { ...initVersus(ids), scores: { a: 3, b: 0, c: 2.5 } };
    expect(nextPair(s, ids)).toEqual(["a", "c"]);
  });

  it("breaks ties by fewer comparisons", () => {
    const ids = ["a", "b", "c", "d"];
    const s = { ...initVersus(ids), comparisons: { a: 2, b: 2, c: 0, d: 0 } };
    expect(nextPair(s, ids)).toEqual(["c", "d"]);
  });

  it("stops after four rounds", () => {
    const ids = ["a", "b", "c", "d", "e"];
    let s = initVersus(ids);
    for (let i = 0; i < MAX_ROUNDS; i++) {
      const p = nextPair(s, ids)!;
      s = recordChoice(s, p[0], p[1]);
    }
    expect(nextPair(s, ids)).toBeNull();
  });
});
