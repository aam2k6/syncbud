import { describe, expect, it } from "vitest";
import { ONBOARDING_CAP, PROFILE_CAP, canAdd, fromServer, moveHobby, type Hobby } from "@/lib/profile-store";

const h = (label: string, id = label): Hobby => ({ id, label, path: ["Games", label], status: "ready", source: "drawer" });

describe("hobby caps (FR-PROF-3, ADR-000)", () => {
  it("allows 5 in onboarding and 10 in the profile", () => {
    expect(ONBOARDING_CAP).toBe(5);
    expect(PROFILE_CAP).toBe(10);
    const five = ["a", "b", "c", "d", "e"].map((x) => h(x));
    expect(canAdd(five.slice(0, 4), { label: "x" }, ONBOARDING_CAP).ok).toBe(true);
    expect(canAdd(five, { label: "x" }, ONBOARDING_CAP).ok).toBe(false);
    expect(canAdd(five, { label: "x" }, PROFILE_CAP).ok).toBe(true);
  });

  it("rejects duplicates case-insensitively", () => {
    expect(canAdd([h("Chess")], { label: "chess" }, PROFILE_CAP).ok).toBe(false);
  });

  it("reorders without losing items", () => {
    const list = ["a", "b", "c"].map((x) => h(x));
    expect(moveHobby(list, 0, 2).map((x) => x.id)).toEqual(["b", "c", "a"]);
    expect(moveHobby(list, 0, 5)).toBe(list);
  });
});

describe("D-072 server rows as the UI shows them", () => {
  const row = {
    id: "11111111-1111-4111-8111-111111111111",
    label: "chess",
    node_path: ["22222222-2222-4222-8222-222222222222"],
    weight: 0,
    status: "resolving" as const,
    source: "onboarding" as const,
    removed_at: null,
    category: "games" as const,
    labels: [],
    qid: null,
  };

  it("shows the category and the learner's text while resolving", () => {
    const v = fromServer(row);
    expect(v.path).toEqual(["Games", "chess"]);
    expect(v.nodeId).toBeUndefined();
  });

  it("shows the linked labels and keeps the picked item once resolved", () => {
    const l1 = "33333333-3333-4333-8333-333333333333";
    const v = fromServer(
      { ...row, status: "ready", node_path: [row.node_path[0]!, l1], labels: ["Chess", "Chess openings"], qid: "Q718" },
      { ...h("Chess", row.id), qid: "Q718", description: "strategy board game" },
    );
    expect(v.label).toBe("Chess");
    expect(v.path).toEqual(["Games", "Chess", "Chess openings"]);
    expect(v.nodeId).toBe(l1);
    expect(v.description).toBe("strategy board game");
  });
});
