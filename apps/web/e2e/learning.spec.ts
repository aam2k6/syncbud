import { expect, test, type Page, type Response } from "@playwright/test";
import { expectNoAxeViolations, next, skip, startFresh } from "./helpers";

// M1 acceptance 3: add an aim -> progress -> concept map -> concept -> complete Transfer items
// -> UNDERSTOOD, on the local stack with recorded model responses (docker-compose.e2e.yml).
// The browser cannot know correct answers, so it asks the test-only answer key (D-018), which
// asks the kernels: nothing is solved here.
const API = process.env.E2E_API_URL ?? "http://localhost:8000";
export const E2E_AIM = "How binary search works";

type Card = { item_id: string; answer: { kind: string }; feedback: unknown };

function openCard(view: { a2ui: unknown[] }): Card | null {
  let found: Card | null = null;
  for (const m of view.a2ui as { updateComponents?: { components: (Card & { component: string })[] } }[]) {
    for (const c of m.updateComponents?.components ?? []) if (c.component === "ScenarioCard" && c.feedback == null) found = c;
  }
  return found;
}

async function finishOnboardingPlain(page: Page) {
  await startFresh(page);
  await page.getByRole("button", { name: "Decide later" }).click();
  await skip(page);
  await page.getByLabel(/Teach me plain/).check();
  await next(page);
  await page.getByRole("button", { name: "Start" }).click();
  await page.waitForURL("**/home");
}

test("M1: aim to concept map to UNDERSTOOD with checked Transfer items", async ({ page }) => {
  test.setTimeout(6 * 60_000); // CPU-only compile from cassettes: embeddings and kernel checks
  await finishOnboardingPlain(page);

  await page.getByTestId("aim-input").fill(E2E_AIM);
  await page.getByRole("button", { name: "Build my map" }).click();
  await page.waitForURL("**/aims/**");
  await expect(page.getByTestId("aim-title")).toHaveText(E2E_AIM);
  await expect(page.getByTestId("compile-progress")).toBeVisible();
  await expectNoAxeViolations(page);

  const start = page.getByTestId("start-here");
  await expect(start).toBeVisible({ timeout: 5 * 60_000 });
  await expect(page.getByTestId("concept-list")).toBeVisible();
  await expect(page.getByText("Sources")).toBeVisible();
  await expectNoAxeViolations(page);

  const token = await page.evaluate(() => window.localStorage.getItem("syncbud.guestToken"));
  let view: { a2ui: unknown[]; stage: string } | null = null;
  const capture = async (r: Response) => {
    if (r.request().method() !== "POST" || !r.ok()) return;
    if (r.url().endsWith("/start")) view = (await r.json()) as typeof view;
    if (r.url().endsWith("/v1/actions")) view = ((await r.json()) as { concept: typeof view }).concept;
  };
  page.on("response", (r) => void capture(r));

  await start.click();
  await page.waitForURL("**/concepts/**");
  await expect(page.getByTestId("teach-card")).toBeVisible();
  await expect.poll(() => view !== null).toBe(true);
  await expectNoAxeViolations(page);

  for (let i = 0; i < 12; i++) {
    if (await page.getByTestId("understood").isVisible()) break;
    const card = openCard(view!);
    expect(card, "an open item").not.toBeNull();
    const res = await page.request.get(`${API}/v1/test/answer/${card!.item_id}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(res.ok()).toBe(true);
    const { answer } = (await res.json()) as { answer: string };
    const active = page.getByTestId("scenario-card").last();
    if (card!.answer.kind === "choice") await active.locator(`input[type=radio][value="${answer}"]`).check();
    else await active.getByRole("textbox").fill(answer);
    const before = view;
    await active.getByRole("button", { name: "Check" }).click();
    await expect.poll(() => view !== before).toBe(true);
    await expect(page.getByText("Correct").first()).toBeVisible();
  }
  await expect(page.getByTestId("understood")).toBeVisible();
  await expect(page.getByTestId("concept-stage")).toHaveText("Understood");
  await expectNoAxeViolations(page);

  // Back on the map, the concept shows as understood.
  await page.getByRole("link", { name: "Back to the map for the next concept" }).click();
  await expect(page.getByTestId("concept-list")).toContainText("Understood");
});
