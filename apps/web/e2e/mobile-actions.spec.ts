// Design review 2 (Akul, D-068): on a phone and on a laptop-sized window, each onboarding step's primary action is on screen
// and nothing (the loadout tray, the sticky header) covers it. A trial click runs Playwright's
// full actionability check, including "receives events" at its centre, without clicking.
import { expect, type Locator, type Page, test } from "@playwright/test";
import { startFresh } from "./helpers";

async function reachable(page: Page, action: Locator) {
  await expect(action).toBeInViewport();
  await action.click({ trial: true });
  const box = await action.boundingBox();
  const tray = await page.getByTestId("loadout-bar").boundingBox();
  expect(box && tray && box.y + box.height <= tray.y).toBeTruthy(); // fully above the tray
}

for (const [device, use] of [
  ["mobile", { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true }],
  ["desktop", { viewport: { width: 1280, height: 860 } }],
] as const) {
  test.describe(device, () => {
    test.use(use);
    test("primary action is visible and clickable on every onboarding step", async ({
      page,
    }) => {
      await startFresh(page);
      await page
        .getByLabel("What do you want to understand?")
        .fill("Bayes' theorem");
      const nextBtn = page.getByRole("button", { name: "Next", exact: true });
      await reachable(page, nextBtn);
      await nextBtn.click();

      await expect(page.getByTestId("step-categories")).toBeVisible();
      await page.getByRole("button", { name: /Games/ }).click();
      await page.getByRole("button", { name: /Sports/ }).click();
      await reachable(page, nextBtn);
      await nextBtn.click();

      await expect(page.getByTestId("step-favourites")).toBeVisible();
      for (const name of ["Among Us", "Badminton", "Minecraft"]) {
        await page.getByRole("button", { name, exact: true }).click();
      }
      await reachable(page, nextBtn);
      await nextBtn.click();

      const versus = page.getByTestId("step-versus");
      await expect(versus).toBeVisible();
      for (let i = 0; i < 3; i++) {
        const card = versus.getByRole("button").first();
        await reachable(page, card);
        await card.click();
      }

      await expect(page.getByTestId("step-preview")).toBeVisible();
      const start = page.getByRole("button", { name: "Start" });
      await reachable(page, start);
      await start.click();
      await page.waitForURL("**/aims/**");
    });
  });
}
