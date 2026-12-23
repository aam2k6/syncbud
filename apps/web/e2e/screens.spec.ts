// Screenshots of the key screens for design review and docs/demos/M2.md (not a test gate).
// Run: SCREENSHOT_DIR=<dir> pnpm exec playwright test e2e/screens.spec.ts
import { devices, expect, test } from "@playwright/test";
import { next, startFresh } from "./helpers";

const dir = process.env.SCREENSHOT_DIR;
// The device preset pins a browser type, which test.use cannot change inside a describe.
const pixel7 = Object.fromEntries(Object.entries(devices["Pixel 7"]).filter(([k]) => k !== "defaultBrowserType"));
test.skip(!dir, "set SCREENSHOT_DIR to take screenshots");

for (const scheme of ["light", "dark"] as const) {
  for (const [device, use] of [
    ["desktop", { viewport: { width: 1280, height: 860 } }],
    ["mobile", pixel7],
  ] as const) {
    test.describe(`${device} ${scheme}`, () => {
      test.use({ ...use, colorScheme: scheme });
      test("onboarding and home", async ({ page }) => {
        const shot = async (name: string) => {
          await page.waitForTimeout(600); // let entry animations settle
          await page.screenshot({ path: `${dir}/${name}-${device}-${scheme}.png`, fullPage: false });
        };
        await startFresh(page);
        await page.getByLabel("What do you want to understand?").fill("Bayes' theorem");
        await shot("1-aim");
        await next(page);
        await page.getByRole("button", { name: /Games/ }).click();
        await page.getByRole("button", { name: /Sports/ }).click();
        await shot("2-categories");
        await next(page);
        for (const h of ["Among Us", "Badminton", "Minecraft"]) await page.getByRole("button", { name: h }).click();
        await shot("3-favourites");
        await next(page);
        await expect(page.getByTestId("step-versus")).toBeVisible();
        await shot("4-versus");
        for (let i = 0; i < 3; i++) await page.getByTestId("step-versus").getByRole("button").first().click();
        await expect(page.getByTestId("step-preview")).toBeVisible();
        await shot("5-preview");
        await page.getByRole("button", { name: "Start" }).click();
        await page.waitForURL("**/aims/**");
        await shot("6-aim-map");
        await page.goto("/home");
        await expect(page.getByTestId("home-hobbies")).toBeVisible();
        await shot("7-home");
        await page.getByRole("button", { name: /Add \/ Edit Hobbies/ }).first().click();
        await shot("8-drawer");
      });
    });
  }
}
