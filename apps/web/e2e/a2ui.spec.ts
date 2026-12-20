import { expect, test } from "@playwright/test";
import { expectNoAxeViolations } from "./helpers";

test("ADR-001: recorded A2UI v1.0 stream renders, invalid component falls back", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/dev/a2ui");
  await expect(page.locator(".katex").first()).toBeVisible();
  await expect(page.getByText("Bayes' theorem")).toBeVisible();
  await expect(page.getByText("This part could not be shown.")).toBeVisible();
  expect(errors).toEqual([]);
  await expectNoAxeViolations(page);
});
