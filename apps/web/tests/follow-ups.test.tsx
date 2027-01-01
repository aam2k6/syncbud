// D-067: follow-up chips (general chip first, specific one after it is picked) and one
// hobby per Wikidata item.
import type { OnboardingCategoriesType } from "@syncbud/schemas";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { HobbyPicker } from "@/components/HobbyPicker";
import { canAdd, type Hobby } from "@/lib/profile-store";

vi.mock("@/lib/session", () => ({ useSession: () => ({ session: { status: "loading" } }) }));

const cats: OnboardingCategoriesType["categories"] = [
  {
    id: "science_nature",
    label: "Science and nature",
    suggestions: [
      {
        id: "Q333",
        label: "Astronomy",
        description: "science of celestial objects",
        follow_ups: [{ id: "Q1640824", label: "Amateur astronomy", description: "hobby" }],
      },
      { id: "Q7150", label: "Gardening", description: null },
    ],
  },
];

describe("D-067 follow-up chips", () => {
  it("shows the specific chip only after its general chip is picked", () => {
    const onPick = vi.fn();
    const { rerender } = render(<HobbyPicker categories={cats} chosen={[]} onPick={onPick} />);
    expect(screen.queryByText("Amateur astronomy")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Astronomy" }));
    expect(onPick.mock.calls[0]?.[0]).toMatchObject({ qid: "Q333", label: "Astronomy", seed: true });
    rerender(<HobbyPicker categories={cats} chosen={[{ qid: "Q333", label: "Astronomy" }]} onPick={onPick} />);
    expect(screen.getByTestId("follow-ups").textContent).toContain("More specific than Astronomy");
    fireEvent.click(screen.getByRole("button", { name: "Amateur astronomy" }));
    expect(onPick.mock.calls[1]?.[0]).toMatchObject({ qid: "Q1640824" });
  });

  it("finds follow-ups by search too", () => {
    render(<HobbyPicker categories={cats} chosen={[]} onPick={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Search for any hobby"), { target: { value: "amateur" } });
    expect(screen.getByRole("button", { name: "Amateur astronomy" })).toBeTruthy();
  });
});

describe("D-067 one hobby per item", () => {
  it("refuses the same QID from another card, even under another label", () => {
    const one: Hobby = { id: "a", qid: "Q864", label: "Pokémon", path: ["Games", "Pokémon"], status: "ready", source: "onboarding" };
    expect(canAdd([], { qid: "Q864", label: "Pokémon" }, 5).ok).toBe(true);
    expect(canAdd([one], { qid: "Q864", label: "Pokemon" }, 5).ok).toBe(false);
    expect(canAdd([one], { qid: "Q9", label: "Pokémon" }, 5).ok).toBe(true); // another item, same name
    expect(canAdd([one], { label: "pokémon" }, 5).ok).toBe(false); // typed name: the name decides
  });
});
