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

beforeEach(() => api.createHobby.mockReset());

describe("D-116 adding a hobby that is already there", () => {
  it("a typed name the server knows under another title is 'already in your hobbies'", async () => {
    const known = row({ status: "ready", qid: "Q2736", labels: ["Association football"], node_path: ["n0", "n1"] });
    const r = await profile([known]);
    api.createHobby.mockResolvedValue(known);
    const res = await act(() => r.current.add({ ...pick, label: "football" }));
    expect(res).toEqual({ ok: false, reason: "Association football is already in your hobbies." });
    expect(r.current.hobbies).toHaveLength(1);
  });

  it("a look-alike picked while the first is being looked up asks to try again", async () => {
    const r = await profile([]);
    api.createHobby.mockResolvedValue(row({ label: "Chess" }));
    expect(await act(() => r.current.add({ ...pick, label: "Chess", qid: "Q718" }))).toEqual({ ok: true });
    const res = await act(() => r.current.add({ ...pick, label: "Chess", qid: "Q2" }));
    expect(res).toMatchObject({ ok: false, reason: expect.stringContaining("Still looking up your other “Chess”") });
    expect(r.current.hobbies).toHaveLength(1);
  });

  it("shows plain words, never a technical error", async () => {
    const r = await profile([]);
    api.createHobby.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await act(() => r.current.add({ ...pick, label: "Go" }))).toEqual({ ok: false, reason: "Something went wrong. Try again." });
    api.createHobby.mockRejectedValueOnce(new ApiError(409, "You have 10 hobbies."));
    expect(await act(() => r.current.add({ ...pick, label: "Go" }))).toEqual({ ok: false, reason: "You have 10 hobbies." });
  });
});
