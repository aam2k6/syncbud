// D-116: what the learner is told when the server answers with a hobby that was already there.
import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import { ProfileProvider, useProfile } from "@/lib/profile-store";

const api = vi.hoisted(() => ({ getHobbies: vi.fn(), createHobby: vi.fn() }));
vi.mock("@/lib/api", async (orig) => ({ ...(await orig<typeof import("@/lib/api")>()), ...api }));
vi.mock("@/lib/stream", () => ({ useSessionStream: () => "live" }));
const ready = { session: { status: "ready", token: "tok" } };
vi.mock("@/lib/session", () => ({ useSession: () => ready }));

const A = "7c9e6679-7425-40de-944b-e07fc1f90ae7";
const row = (over: object) => ({ id: A, label: "football", node_path: ["n0"], weight: 1, status: "resolving", source: "drawer", removed_at: null, ...over });
const pick = { source: "drawer" as const, category: "sports" };

async function profile(rows: object[]) {
  api.getHobbies.mockResolvedValue({ hobbies: rows });
  const { result } = renderHook(() => useProfile(), { wrapper: ProfileProvider });
  await waitFor(() => expect(result.current.loaded).toBe(true));
  return result;
}

beforeEach(() => {
  api.createHobby.mockReset(); // braces: a returned mock would run as the clean-up
});

describe("D-116 adding a hobby that is already there", () => {
  it("a typed name the server knows under another title is 'already in your hobbies'", async () => {
    const known = row({ status: "ready", qid: "Q2736", labels: ["Association football"], node_path: ["n0", "n1"] });
    const r = await profile([known]);
    api.createHobby.mockResolvedValue({ row: known, created: false });
    const res = await act(() => r.current.add({ ...pick, label: "football" }));
    expect(res).toEqual({ ok: false, reason: "Association football is already in your hobbies." });
    expect(r.current.hobbies).toHaveLength(1);
  });

  it("says so when a look-alike is picked while the first is being looked up", async () => {
    const r = await profile([]);
    api.createHobby.mockResolvedValueOnce({ row: row({ label: "Chess" }), created: true });
    api.createHobby.mockResolvedValueOnce({ row: row({ label: "Chess" }), created: false });
    expect(await act(() => r.current.add({ ...pick, label: "Chess", qid: "Q718" }))).toEqual({ ok: true });
    const res = await act(() => r.current.add({ ...pick, label: "Chess", qid: "Q2" }));
    expect(res).toMatchObject({ ok: false, reason: expect.stringContaining("Your other “Chess” is still being looked up") });
    expect(r.current.hobbies).toHaveLength(1);
  });

  it("two quick picks sharing a name never turn the first into the second", async () => {
    const r = await profile([]);
    const answers: ((v: unknown) => void)[] = [];
    api.createHobby.mockImplementation(() => new Promise((ok) => answers.push(ok)));
    let game: unknown, musical: unknown;
    await act(async () => {
      void r.current.add({ ...pick, label: "Chess", qid: "Q718" }).then((x) => (game = x));
      void r.current.add({ ...pick, label: "Chess", qid: "Q2" }).then((x) => (musical = x));
    });
    await act(async () => answers[1]!({ row: row({ label: "Chess" }), created: false })); // the second answer first
    await act(async () => answers[0]!({ row: row({ label: "Chess" }), created: true }));
    expect(game).toEqual({ ok: true });
    expect(musical).toMatchObject({ ok: false });
    expect(r.current.hobbies.map((h) => h.qid)).toEqual(["Q718"]);
  });

  it("shows a hobby whose first answer was lost", async () => {
    const r = await profile([]);
    api.createHobby.mockResolvedValue({ row: row({ label: "Go" }), created: false });
    expect(await act(() => r.current.add({ ...pick, label: "Go" }))).toEqual({ ok: true });
    expect(r.current.hobbies.map((h) => h.id)).toEqual([A]);
  });

  it("a retry after a lost answer adds the look-alike, not a claim about the first", async () => {
    const r = await profile([row({ label: "Chess", qid: "Q718", status: "ready", labels: ["Chess"], node_path: ["n0", "n1"] })]);
    const second = "7c9e6679-7425-40de-944b-e07fc1f90ae8";
    api.createHobby.mockResolvedValue({ row: row({ id: second, label: "Chess", qid: "Q2" }), created: false });
    expect(await act(() => r.current.add({ ...pick, label: "Chess", qid: "Q2" }))).toEqual({ ok: true });
    expect(r.current.hobbies.map((h) => h.qid)).toEqual(["Q718", "Q2"]);
  });

  it("a retry before the look-up says what is known, and shows the hobby", async () => {
    // the same item or another with its name: the server cannot say yet
    const r = await profile([]);
    api.createHobby.mockResolvedValue({ row: row({ label: "Chess", qid: null }), created: false });
    const res = await act(() => r.current.add({ ...pick, label: "Chess", qid: "Q718" }));
    expect(res).toEqual({
      ok: false,
      reason: "A hobby called “Chess” is already in your hobbies and is still being looked up. If it is a different one, remove it first.",
    });
    expect(r.current.hobbies.map((h) => [h.id, h.qid])).toEqual([[A, undefined]]);
  });

  it("the same for a retried look-alike next to a settled first hobby", async () => {
    const r = await profile([row({ label: "Chess", qid: "Q718", status: "ready", labels: ["Chess"], node_path: ["n0", "n1"] })]);
    const second = "7c9e6679-7425-40de-944b-e07fc1f90ae8";
    api.createHobby.mockResolvedValue({ row: row({ id: second, label: "Chess", qid: null }), created: false });
    const res = await act(() => r.current.add({ ...pick, label: "Chess", qid: "Q2" }));
    expect(res).toMatchObject({ ok: false, reason: expect.stringContaining("is still being looked up") });
    expect(r.current.hobbies.map((h) => h.id)).toEqual([A, second]);
  });

  it("shows plain words, never a technical error", async () => {
    const r = await profile([]);
    api.createHobby.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await act(() => r.current.add({ ...pick, label: "Go" }))).toEqual({ ok: false, reason: "Something went wrong. Try again." });
    api.createHobby.mockRejectedValueOnce(new ApiError(409, "You have 10 hobbies."));
    expect(await act(() => r.current.add({ ...pick, label: "Go" }))).toEqual({ ok: false, reason: "You have 10 hobbies." });
  });
});
