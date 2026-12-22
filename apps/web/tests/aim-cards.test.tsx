import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AimCards } from "@/aims/AimCards";
import { HAS_MAP, TERMINAL } from "@/aims/progress";

const aim = (status: string) => ({
  aim_id: "00000000-0000-4000-8000-000000000001",
  text: "Plate tectonics",
  status: status as "partial",
  message: "3 of 13 concepts are still being prepared.",
  concept_count: 13,
  created_at: "2026-12-22T12:00:00Z",
});

describe("D-032 partial maps", () => {
  it("shows a partial map as partly ready, never as ready, with its concept count", () => {
    render(<AimCards aims={[aim("partial")]} progress={{}} />);
    expect(screen.getByText("Partly ready")).toBeTruthy();
    expect(screen.queryByText("Ready")).toBeNull();
    expect(screen.getByText("13 concepts")).toBeTruthy();
  });

  it("treats partial as finished and openable", () => {
    expect(TERMINAL.has("partial") && HAS_MAP.has("partial") && !HAS_MAP.has("failed")).toBe(true);
  });
});
