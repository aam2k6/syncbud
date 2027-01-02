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

// D-103: text that is not an answer gets a hint in view, and the question stays open. The binary
// search map has only multiple-choice questions, so this uses the Bayes map from onboarding.
test("D-103: a typed answer that is no answer gets a hint, and the question stays open", async ({ page }) => {
  test.setTimeout(6 * 60_000);
  await finishOnboardingPlain(page);
  await page.getByTestId("aim-input").fill("Bayes' theorem");
  await page.getByRole("button", { name: "Build my map" }).click();
  await page.waitForURL("**/aims/**");
  await expect(page.getByTestId("start-here")).toBeVisible({ timeout: 5 * 60_000 });

  const token = await page.evaluate(() => window.localStorage.getItem("syncbud.guestToken"));
  const headers = { Authorization: `Bearer ${token}` };
  const aimId = page.url().split("/aims/")[1]!.split(/[?#]/)[0]!;
  const map = (await (await page.request.get(`${API}/v1/aims/${aimId}/map`, { headers })).json()) as {
    concepts: { concept_id: string; oracle: string }[];
  };
  const typed = map.concepts.find((c) => c.oracle !== "rubric");
  expect(typed, "the recorded Bayes map has a maths or code concept").toBeTruthy();

  // FR-LOOP-3: a concept with exact answers starts with a worked example (D-130)
  await page.goto(`/concepts/${typed!.concept_id}`);
  await expect(page.getByTestId("timeline")).toBeVisible();
  await expect(page.getByTestId("concept-stage")).toHaveText("Learning");
  await expectNoAxeViolations(page);
  const ask = page.getByTestId("prediction");
  await ask.getByRole("textbox").fill("not an answer");
  await ask.getByRole("button", { name: "Check" }).click();
  await expect(page.getByTestId("answer-error")).toContainText("Type a");
  await ask.getByRole("textbox").fill("-999");
  await page.keyboard.press("Enter"); // no mouse needed
  const results = page.getByTestId("prediction-result");
  await expect(results).toHaveCount(1);
  await expect(results.first()).toContainText("Not quite");
  await expect(results.first()).toBeFocused();
  await expect(page.getByTestId("answer-error")).toBeEmpty();
  await page.reload(); // the prediction was kept
  await expect(results).toHaveCount(1);
  await ask.getByRole("button", { name: "Show me" }).click();
  await expect(results).toHaveCount(2);
  const nextStep = page.getByTestId("teach-next");
  await expect(nextStep.getByRole("button").first()).toHaveText("Another example"); // both missed
  await expectNoAxeViolations(page);

  const tried = page.waitForResponse((r) => r.url().endsWith("/v1/actions"));
  await nextStep.getByRole("button", { name: "Let me try" }).click();
  const card = openCard(((await (await tried).json()) as { concept: { a2ui: unknown[] } }).concept);
  expect(card?.answer.kind, "a question with a typed answer").not.toBe("choice");
  const active = page.getByTestId("scenario-card").last();
  await active.getByRole("textbox").fill("not an answer");
  await active.getByRole("button", { name: "Check" }).click();
  await expect(page.getByTestId("answer-error")).toContainText("Type a");
  await expect(page.getByTestId("answer-error")).toBeInViewport();
  await expectNoAxeViolations(page);

  const res = await page.request.get(`${API}/v1/test/answer/${card!.item_id}`, { headers });
  expect(res.ok()).toBe(true);
  await active.getByRole("textbox").fill(((await res.json()) as { answer: string }).answer);
  await active.getByRole("button", { name: "Check" }).click();
  await expect(page.getByText("Correct").first()).toBeVisible();
  await expect(page.getByTestId("answer-error")).toBeEmpty();
});

// D-036 (ADR-007 condition): a concept whose details are still being filled in is shown as
// "Being prepared", cannot be opened, and the rest of the map stays usable. The fill job
// itself is covered by the worker tests; here the test-only route marks a compiled concept.
test("D-036: concepts still being prepared are marked and stay closed", async ({ page }) => {
  test.setTimeout(6 * 60_000); // a cache hit after the test above; a full compile when run alone
  await finishOnboardingPlain(page);
  await page.getByTestId("aim-input").fill(E2E_AIM);
  await page.getByRole("button", { name: "Build my map" }).click();
  await page.waitForURL("**/aims/**");
  await expect(page.getByTestId("start-here")).toBeVisible({ timeout: 5 * 60_000 });

  const token = await page.evaluate(() => window.localStorage.getItem("syncbud.guestToken"));
  const headers = { Authorization: `Bearer ${token}` };
  const aimId = page.url().split("/aims/")[1]!.split(/[?#]/)[0]!;
  const map = (await (await page.request.get(`${API}/v1/aims/${aimId}/map`, { headers })).json()) as {
    concepts: { concept_id: string; label: string }[];
    start_concept_id: string;
  };
  const target = map.concepts.find((c) => c.concept_id !== map.start_concept_id)!;
  const mark = await page.request.post(`${API}/v1/test/concepts/${target.concept_id}/preparing`, { headers });
  expect(mark.status()).toBe(204);

  await page.reload();
  await expect(page.getByTestId("aim-partial")).toContainText("1 of");
  await expect(page.getByTestId("concept-list")).toContainText("Being prepared");
  await expect(page.getByTestId("start-here")).toBeVisible();
  await expectNoAxeViolations(page);
  const escaped = target.label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  await page.getByTestId("concept-list").getByRole("button", { name: new RegExp(escaped) }).click();
  await expect(page.getByTestId("preparing-notice")).toContainText("is still being prepared");
  expect(page.url()).toContain(`/aims/${aimId}`);

  await page.goto(`/concepts/${target.concept_id}`);
  await expect(page.getByTestId("concept-preparing")).toBeVisible();
  await expectNoAxeViolations(page);
});
