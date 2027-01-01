import { expect, test } from "@playwright/test";
import { expectNoAxeViolations, next, skip, startFresh } from "./helpers";

test.describe("FR-HOB-1 onboarding", () => {
  test("happy path: aim, categories, favourites, versus, preview, home", async ({ page }) => {
    await startFresh(page);
    await expectNoAxeViolations(page);
    await page.getByLabel("What do you want to understand?").fill("Bayes' theorem");
    await next(page);

    await expect(page.getByTestId("step-categories")).toBeVisible();
    await page.getByRole("button", { name: /Games/ }).click();
    await page.getByRole("button", { name: /Sports/ }).click();
    await expect(page.getByRole("button", { name: /Games/ })).toHaveAttribute("aria-pressed", "true");
    await expectNoAxeViolations(page);
    await next(page);

    await expect(page.getByTestId("step-favourites")).toBeVisible();
    await page.getByRole("button", { name: "Among Us" }).click();
    await page.getByRole("button", { name: "Badminton" }).click();
    await page.getByRole("button", { name: "Minecraft" }).click();
    const loadout = page.getByTestId("loadout-bar");
    await expect(loadout.getByText("Among Us")).toBeVisible();
    await expect(loadout.getByText("3 of 5 hobby slots filled")).toBeAttached();
    await expectNoAxeViolations(page);
    await next(page);

    await expect(page.getByTestId("step-versus")).toBeVisible();
    await expectNoAxeViolations(page);
    // Three hobbies give three pairs; answer them all by tapping.
    for (let i = 0; i < 3; i++) {
      await page.getByTestId("step-versus").getByRole("button").first().click();
    }
    await expect(page.getByTestId("step-preview")).toBeVisible();
    await expect(page.getByTestId("preview")).toContainText("until we have a checked match for");
    await expectNoAxeViolations(page);

    await page.getByRole("button", { name: "Start" }).click();
    // M1: an aim typed in onboarding is compiled; its page opens.
    await page.waitForURL("**/aims/**");
    await expect(page.getByTestId("aim-title")).toContainText("Bayes' theorem");
    await page.getByRole("link", { name: "← All aims" }).click();
    await page.waitForURL("**/home");
    await expect(page.getByTestId("home-hobbies")).toContainText("Among Us");
    await expect(page.getByTestId("aim-list")).toContainText("Bayes' theorem");
    await expect(page.getByTestId("stream-status")).toHaveAttribute("data-stream", "live");
    await expectNoAxeViolations(page);
  });

  test("every step but favourites can be skipped", async ({ page }) => {
    await startFresh(page);
    await page.getByRole("button", { name: "Decide later" }).click();
    await skip(page); // categories
    await expect(page.getByTestId("step-favourites")).toBeVisible();
    await expect(page.getByRole("button", { name: "Skip", exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Next", exact: true })).toBeDisabled();
    await page.getByRole("button", { name: "Among Us" }).click();
    await page.getByRole("button", { name: "Basketball", exact: true }).click();
    await next(page);
    await expect(page.getByTestId("step-versus")).toBeVisible();
    await skip(page); // versus
    await expect(page.getByTestId("step-preview")).toBeVisible();
    await page.getByRole("button", { name: "Start" }).click();
    await page.waitForURL("**/home");
  });

  test("Teach me plain finishes without a hobby", async ({ page }) => {
    await startFresh(page);
    await page.getByRole("button", { name: "Decide later" }).click();
    await skip(page);
    await page.getByLabel(/Teach me plain/).check();
    await next(page);
    await expect(page.getByTestId("preview")).toContainText("Ready to learn");
    await page.getByRole("button", { name: "Start" }).click();
    await page.waitForURL("**/home");
    await expect(page.getByText("Learning plain.")).toBeVisible();
  });

  test("onboarding caps hobbies at five", async ({ page }) => {
    await startFresh(page);
    await page.getByRole("button", { name: "Decide later" }).click();
    await page.getByRole("button", { name: /Games/ }).click();
    await next(page);
    for (const name of ["Among Us", "Minecraft", "League of Legends", "Valorant"]) {
      await page.getByRole("button", { name }).click();
    }
    await page.getByLabel("Search for any hobby").fill("Kite flying");
    await page.getByRole("button", { name: "Add “Kite flying”" }).click();
    await expect(page.getByTestId("loadout-bar").getByText("5 of 5 hobby slots filled")).toBeAttached();
    const remaining = page.getByTestId("step-favourites").getByRole("button", { pressed: false, disabled: true });
    expect(await remaining.count()).toBeGreaterThan(0);
  });

  test("FR-HOB-3: search shows results with descriptions; picking one fills a slot", async ({ page }) => {
    await startFresh(page);
    await page.getByRole("button", { name: "Decide later" }).click();
    await page.getByRole("button", { name: /Games/ }).click();
    await next(page);
    await page.getByLabel("Search for any hobby").fill("kites");
    const results = page.getByTestId("search-results");
    await expect(results.getByText("water sport using a kite and a board")).toBeVisible();
    await expectNoAxeViolations(page);
    await results.getByRole("button", { name: /Kitesurfing/ }).click();
    await expect(page.getByTestId("loadout-bar").getByText("1 of 5 hobby slots filled")).toBeAttached();
  });

  test("keyboard only: whole flow without a mouse, versus by arrow keys", async ({ page }) => {
    await startFresh(page);
    // The aim field takes focus on load; typing before hydration focuses it is lost.
    const aim = page.getByLabel("What do you want to understand?");
    await expect(aim).toBeFocused();
    await page.keyboard.type("Recursion");
    await expect(aim).toHaveValue("Recursion");
    const press = async (name: string) => {
      for (let i = 0; i < 80; i++) {
        await page.keyboard.press("Tab");
        const focused = await page.evaluate(() => document.activeElement?.textContent?.trim() ?? "");
        if (focused === name) return page.keyboard.press("Enter");
      }
      throw new Error(`could not reach "${name}" by Tab`);
    };
    await press("Next");
    await press("Games");
    await press("Next");
    await press("Among Us");
    await press("Minecraft");
    await press("Next");
    await expect(page.getByTestId("step-versus")).toBeVisible();
    await page.keyboard.press("ArrowLeft");
    await expect(page.getByTestId("step-preview")).toBeVisible();
    await press("Start");
    await page.waitForURL("**/aims/**");
  });

  test("a returning learner lands on Home (FR-ONB-1)", async ({ page }) => {
    await startFresh(page);
    await page.getByRole("button", { name: "Decide later" }).click();
    await skip(page);
    await page.getByLabel(/Teach me plain/).check();
    await next(page);
    await page.getByRole("button", { name: "Start" }).click();
    await page.waitForURL("**/home");
    await page.goto("/");
    await page.waitForURL("**/home");
  });
});
