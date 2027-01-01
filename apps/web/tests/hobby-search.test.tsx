// FR-HOB-3: the Favourites picker finds built-in chips at once and asks the server for the rest.
import type { OnboardingCategoriesType } from "@syncbud/schemas";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HobbyPicker } from "@/components/HobbyPicker";
import { ApiError } from "@/lib/api";

const search = vi.hoisted(() => vi.fn());
const session = vi.hoisted(() => ({ current: { status: "ready", token: "tok" } as { status: string; token?: string } }));
vi.mock("@/lib/session", () => ({ useSession: () => ({ session: session.current }) }));
vi.mock("@/lib/api", async (orig) => ({
  ...(await orig<typeof import("@/lib/api")>()),
  searchHobbies: search,
}));

const cats: OnboardingCategoriesType["categories"] = [
  { id: "games", label: "Games", suggestions: [{ id: "Q1", label: "Chess", description: "board game" }] },
];
const hit = (qid: string, label: string, description: string | null, seed = false) => ({ qid, label, description, seed });
const type = (value: string) => fireEvent.change(screen.getByLabelText("Search for any hobby"), { target: { value } });
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.useFakeTimers();
  search.mockReset();
  session.current = { status: "ready", token: "tok" };
});
afterEach(() => vi.useRealTimers());

describe("FR-HOB-3 hobby search", () => {
  it("waits 250 ms after the last key and asks once", async () => {
    search.mockResolvedValue({ query: "kite", partial: false, results: [] });
    render(<HobbyPicker categories={cats} chosen={[]} onPick={vi.fn()} />);
    type("ki");
    await wait(200);
    type("kite");
    await wait(249);
    expect(search).not.toHaveBeenCalled();
    await wait(1);
    expect(search).toHaveBeenCalledTimes(1);
    expect(search.mock.calls[0]?.slice(0, 2)).toEqual(["tok", "kite"]);
    expect(screen.getByText("Nothing found. You can still add your hobby by name.")).toBeTruthy();
  });

  it("shows look-alikes with descriptions and picks the exact item", async () => {
    search.mockResolvedValue({
      query: "chess",
      partial: false,
      results: [hit("Q1", "Chess", "board game", true), hit("Q2", "Chess", "1984 musical"), hit("Q3", "Chess boxing", "sport")],
    });
    const onPick = vi.fn();
    render(<HobbyPicker categories={cats} chosen={[]} onPick={onPick} />);
    type("chess");
    await wait(250);
    const results = screen.getByTestId("search-results");
    expect(results.querySelectorAll("button")).toHaveLength(2); // the built-in chip is not repeated
    fireEvent.click(screen.getByText("1984 musical"));
    expect(onPick).toHaveBeenCalledWith(expect.objectContaining({ qid: "Q2", description: "1984 musical", seed: false }));
  });

  it("drops a slow answer for an older query", async () => {
    let first: (v: unknown) => void = () => {};
    search.mockImplementationOnce(() => new Promise((r) => (first = r)));
    search.mockResolvedValueOnce({ query: "kite", partial: false, results: [hit("Q9", "Kite flying", "activity")] });
    render(<HobbyPicker categories={cats} chosen={[]} onPick={vi.fn()} />);
    type("ki");
    await wait(250);
    type("kite");
    await wait(250);
    await act(async () => first({ query: "ki", partial: false, results: [hit("Q8", "Kilt", "garment")] }));
    expect(screen.queryByText("Kilt")).toBeNull();
    expect(screen.getByText("Kite flying")).toBeTruthy();
  });

  it("says so when the search is down, and the hobby can still be added by name", async () => {
    search.mockRejectedValue(new TypeError("network"));
    render(<HobbyPicker categories={cats} chosen={[]} onPick={vi.fn()} />);
    type("kite");
    await wait(250);
    expect(screen.getByText(/not answering right now/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Add “kite”" })).toBeTruthy();
  });

  it("shows the server's words when there were too many searches", async () => {
    search.mockRejectedValue(new ApiError(429, "Limit reached: 600 searches per hour. Please try again later."));
    render(<HobbyPicker categories={cats} chosen={[]} onPick={vi.fn()} />);
    type("kite");
    await wait(250);
    expect(screen.getByText("Limit reached: 600 searches per hour. Please try again later.")).toBeTruthy();
  });

  it("keeps a look-alike pickable when its namesake is already chosen", async () => {
    search.mockResolvedValue({ query: "chess", partial: false, results: [hit("Q2", "Chess", "1984 musical")] });
    const onPick = vi.fn();
    render(<HobbyPicker categories={cats} onlyCategories={["games"]} chosen={[{ qid: "Q1", label: "Chess" }]} onPick={onPick} />);
    type("chess");
    await wait(250);
    const row = screen.getByText("1984 musical").closest("button")!;
    expect(row.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(row);
    expect(onPick).toHaveBeenCalledWith(expect.objectContaining({ qid: "Q2", category: "games" })); // the one open category
  });

  it("gives a built-in hobby found under another name its own category", async () => {
    search.mockResolvedValue({ query: "schach", partial: true, results: [hit("Q1", "Chess", "board game", true)] });
    const onPick = vi.fn();
    render(<HobbyPicker categories={cats} chosen={[]} onPick={onPick} />);
    type("schach");
    await wait(250);
    expect(screen.getByText(/not answering right now/)).toBeTruthy(); // partial: says so, still lists what it has
    fireEvent.click(screen.getByText("board game"));
    expect(onPick).toHaveBeenCalledWith(expect.objectContaining({ qid: "Q1", category: "games", seed: true }));
  });

  it("searches once the session arrives, and says so when it has ended", async () => {
    session.current = { status: "loading" };
    search.mockRejectedValue(new ApiError(401, "You have been signed out. Reload the page to go on."));
    const ui = () => <HobbyPicker categories={cats} chosen={[]} onPick={vi.fn()} />;
    const { rerender } = render(ui());
    type("kite");
    await wait(500);
    expect(search).not.toHaveBeenCalled();
    session.current = { status: "ready", token: "tok" };
    rerender(ui());
    await wait(250);
    expect(search).toHaveBeenCalledTimes(1);
    expect(screen.getByText("You have been signed out. Reload the page to go on.")).toBeTruthy();
  });
});
