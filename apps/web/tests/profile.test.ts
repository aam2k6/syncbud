import { describe, expect, it } from "vitest";
import { ONBOARDING_CAP, PROFILE_CAP, addHobby, moveHobby, type MockHobby } from "@/lib/profile-store";

const h = (label: string): Omit<MockHobby, "id"> => ({ label, path: ["Games", label], status: "ready", source: "drawer" });

describe("hobby caps (FR-PROF-3, ADR-000)", () => {
  it("allows 5 in onboarding and 10 in the profile", () => {
    expect(ONBOARDING_CAP).toBe(5);
    expect(PROFILE_CAP).toBe(10);
    let list: MockHobby[] = [];
    for (let i = 0; i < 5; i++) {
      const r = addHobby(list, h(`h${i}`), ONBOARDING_CAP, `id${i}`);
      if (!r.ok) throw new Error(r.reason);
      list = r.list;
    }
    expect(addHobby(list, h("h5"), ONBOARDING_CAP, "x").ok).toBe(false);
    expect(addHobby(list, h("h5"), PROFILE_CAP, "x").ok).toBe(true);
  });

  it("rejects duplicates case-insensitively", () => {
    const r = addHobby([{ ...h("Chess"), id: "1" }], h("chess"), PROFILE_CAP, "2");
    expect(r.ok).toBe(false);
  });

  it("reorders without losing items", () => {
    const list = ["a", "b", "c"].map((x) => ({ ...h(x), id: x }));
    expect(moveHobby(list, 0, 2).map((x) => x.id)).toEqual(["b", "c", "a"]);
    expect(moveHobby(list, 0, 5)).toBe(list);
  });
});
