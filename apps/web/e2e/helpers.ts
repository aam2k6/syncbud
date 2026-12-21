import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

/** NFR-A11Y-1: no WCAG 2.2 A/AA violations on the current screen. */
export async function expectNoAxeViolations(page: Page) {
  // Scan the settled screen: colours blended mid-fade are not what the learner reads.
  await page.waitForFunction(() => document.getAnimations().every((a) => a.playState !== "running"));
  await page.waitForTimeout(400);
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => `${n.target.join(" ")} (${n.failureSummary ?? ""})`).join("; ")}`)).toEqual([]);
}

export async function startFresh(page: Page) {
  await page.goto("/");
  await page.waitForURL("**/onboarding");
  await expect(page.getByTestId("step-aim")).toBeVisible();
}

export const next = (page: Page) => page.getByRole("button", { name: "Next", exact: true }).click();
export const skip = (page: Page) => page.getByRole("button", { name: "Skip", exact: true }).click();
