import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

/** NFR-A11Y-1: no WCAG 2.2 A/AA violations on the current screen. */
export async function expectNoAxeViolations(page: Page) {
  // Scan the settled screen: colours blended mid-fade are not what the learner reads.
  // Endless animations (progress pulses) never finish: wait only for the ones that end.
  await page.waitForFunction(() =>
    document
      .getAnimations()
      .every((a) => a.playState !== "running" || a.effect?.getComputedTiming().endTime === Infinity),
  );
  await page.waitForTimeout(400);
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => `${n.target.join(" ")} (${n.failureSummary ?? ""})`).join("; ")}`)).toEqual([]);
}

/** FR-HOB-3 in the browser tests: fixed results, so no test calls Wikidata. The server's own
 * search is covered by the API tests. */
export async function stubHobbySearch(page: Page) {
  await page.route("**/v1/hobbies/search?*", (route) => {
    const query = new URL(route.request().url()).searchParams.get("q") ?? "";
    const kites = [
      { qid: "Q900000001", label: "Kite flying", description: "flying a kite for fun or sport", seed: false },
      { qid: "Q900000002", label: "Kitesurfing", description: "water sport using a kite and a board", seed: false },
    ];
    return route.fulfill({ json: { query, partial: false, results: query.toLowerCase().startsWith("kite") ? kites : [] } });
  });
}

export async function startFresh(page: Page) {
  await stubHobbySearch(page);
  await page.goto("/");
  await page.waitForURL("**/onboarding");
  await expect(page.getByTestId("step-aim")).toBeVisible();
}

export const next = (page: Page) => page.getByRole("button", { name: "Next", exact: true }).click();
export const skip = (page: Page) => page.getByRole("button", { name: "Skip", exact: true }).click();
