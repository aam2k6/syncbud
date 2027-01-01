// FR-ONB-1 / FR-ONB-3: the new-account path. The e2e stack offers a fake provider
// (SYNCBUD_OAUTH_MOCK, D-065) that sends the learner straight back to the callback page.
import { expect, test } from "@playwright/test";
import { expectNoAxeViolations, next, startFresh } from "./helpers";

test("a guest signs in mid-onboarding, keeps their picks, and finishes as an account", async ({
  page,
}) => {
  await startFresh(page);
  await page
    .getByLabel("What do you want to understand?")
    .fill("Bayes' theorem");
  await next(page);
  await page.getByRole("button", { name: /Games/ }).click();
  await next(page);
  await page.getByRole("button", { name: "Chess", exact: true }).click();

  await page.getByRole("button", { name: "Sign in" }).click();
  await expectNoAxeViolations(page);
  await page
    .getByRole("button", { name: "Continue with test account" })
    .click();
  await page.waitForURL("**/onboarding");
  await expect(page.getByTestId("signed-in")).toBeVisible();
  // onboarding was not finished, so it continues; the guest's pick is still there
  await expect(page.getByTestId("loadout-bar")).toContainText("Chess");

  const token = await page.evaluate(() =>
    window.localStorage.getItem("syncbud.guestToken"),
  );
  const me = await page.request.get(
    `${process.env.E2E_API_URL ?? "http://localhost:8000"}/v1/me`,
    {
      headers: { Authorization: `Bearer ${token}` },
    },
  );
  expect((await me.json()).kind).toBe("oauth");
});

test("a cancelled sign-in leaves the learner a guest", async ({ page }) => {
  await startFresh(page);
  await page.goto("/auth/callback/mock?error=access_denied");
  await expect(page.getByTestId("auth-callback")).toContainText(
    "Sign-in was cancelled",
  );
  await expectNoAxeViolations(page);
  await page.getByRole("link", { name: "Back to SyncBud" }).click();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});
