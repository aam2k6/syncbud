// Design review fixes (Akul, 2026-12-24): honest preview, plain compile copy, versus cards.
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { COMPILE_STEPS, CompileSteps, edgeBetween, SkeletonMap, stepIndex } from "@/aims/CompileSteps";
import { STAGE_WORDS } from "@/aims/progress";
import { learnThrough } from "@/design/learn-through";
import type { MockHobby } from "@/lib/profile-store";
import { PreviewStep } from "@/onboarding/PreviewStep";
import { VersusStep } from "@/onboarding/VersusStep";

const hobby = (label: string, category: string, description?: string): MockHobby => ({
  id: label,
  label,
  path: [category, label],
  status: "ready",
  source: "onboarding",
  category,
  description,
});

describe("design review 2026-12-24", () => {
  it("FR-HOB-7 the preview shows no example concepts and says what happens next", () => {
    const { container } = render(<PreviewStep top={hobby("Badminton", "sports")} aim="Bayes' theorem" teachPlain={false} />);
    const text = container.textContent ?? "";
    for (const fake of ["Prior", "Likelihood", "Evidence", "Posterior", "example concepts"]) expect(text).not.toContain(fake);
    expect(text).toContain("Your aim: Bayes' theorem");
    expect(text).toContain("show only the matches we have checked");
    expect(container.querySelector("svg text")).toBeNull(); // the skeleton map has no labels
  });

  it("learner copy names no internals", () => {
    const copy = [...Object.values(STAGE_WORDS), ...COMPILE_STEPS.map((s) => s.label)].join(" ").toLowerCase();
    for (const word of ["free", "compiler", "tier", "kernel", "model", "llm"]) expect(copy).not.toContain(word);
    const { container } = render(<CompileSteps stage="grounding" conceptsSoFar={0} />);
    expect(container.textContent).toContain("Usually 1–2 minutes.");
  });

  it("each compile stage maps to one checklist step, done steps before it", () => {
    expect(stepIndex("queued")).toBe(-1);
    expect(stepIndex("consensus")).toBe(stepIndex("candidates"));
    expect(stepIndex("ready")).toBe(COMPILE_STEPS.length);
    render(<CompileSteps stage="validate" conceptsSoFar={7} />);
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(COMPILE_STEPS.length);
    expect(items[stepIndex("validate")]?.getAttribute("aria-current")).toBe("step");
    expect(items[0]?.textContent).toContain("(done)");
    expect(screen.getByText(/7 concepts so far/)).toBeTruthy();
  });

  it("versus cards carry a description, a learn-through hint and keycaps, not key words", () => {
    const { container } = render(
      <VersusStep
        pair={[hobby("Among Us", "games", "2018 video game"), hobby("Badminton", "sports")]}
        round={1}
        onChoose={() => {}}
      />,
    );
    const text = container.textContent ?? "";
    expect(text).toContain("2018 video game");
    expect(text).toContain(`learn through ${learnThrough("games")}`);
    expect(text).toContain(`learn through ${learnThrough("sports")}`);
    expect(container.querySelectorAll("kbd svg").length).toBeGreaterThan(0); // keycap icons
    expect(text.replace(/(Left|Right) arrow key/g, "")).not.toMatch(/Left arrow|Right arrow/);
  });

  it("an unknown category falls back to a general hint", () => {
    expect(learnThrough(undefined)).toBe(learnThrough("something_else"));
    expect(learnThrough("__proto__")).toBe(learnThrough("something_else"));
  });
});

describe("D-066 skeleton map fills in as concepts are found", () => {
  it("lights one node per concept found, never labels, and caps at six", () => {
    const none = render(<SkeletonMap />).container;
    expect(none.querySelectorAll("rect[data-lit]").length).toBe(0);
    const some = render(<SkeletonMap found={3} />).container;
    expect(some.querySelectorAll("rect[data-lit]").length).toBe(3);
    const all = render(<SkeletonMap found={9} />).container;
    expect(all.querySelectorAll("rect[data-lit]").length).toBe(6);
    expect(all.querySelector("svg text")).toBeNull();
  });
});

describe("D-068 outline edges end at the pills", () => {
  const inside = (x: number, y: number, c: readonly [number, number]) =>
    Math.abs(x - c[0]) < 44 && Math.abs(y - c[1]) < 16;
  it("never starts or ends inside a node, for steep and shallow edges", () => {
    for (const [a, b] of [
      [
        [60, 40],
        [120, 120],
      ],
      [
        [190, 30],
        [260, 125],
      ],
      [
        [120, 120],
        [190, 200],
      ],
      [
        [0, 0],
        [300, 10],
      ],
    ] as const) {
      const e = edgeBetween(a, b);
      for (const c of [a, b]) {
        expect(inside(e.x1, e.y1, c)).toBe(false);
        expect(inside(e.x2, e.y2, c)).toBe(false);
      }
    }
  });
});
