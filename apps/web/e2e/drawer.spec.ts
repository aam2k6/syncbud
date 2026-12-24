import { expect, test } from "@playwright/test";
import { expectNoAxeViolations, next, skip, startFresh } from "./helpers";

test.describe("FR-PROF-1/2 hobby drawer", () => {
  test("opens from onboarding preview and from Home; add, reorder, go deeper, remove", async ({ page }) => {
    test.setTimeout(180_000); // Cricket resolves in the worker before its parts exist (D-072)
    await startFresh(page);
    await page.getByRole("button", { name: "Decide later" }).click();
    await skip(page);
    await page.getByRole("button", { name: "Among Us" }).click();
    await next(page);
    await expect(page.getByTestId("step-preview")).toBeVisible();

    // From Preview
    await page.getByRole("button", { name: "+ Add / Edit Hobbies" }).click();
    const drawer = page.getByRole("dialog", { name: "Your hobbies" });
    await expect(drawer).toBeVisible();
    await expect(drawer.getByTestId("hobby-row")).toHaveCount(1);
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
    await page.getByRole("button", { name: "Start" }).click();
    await page.waitForURL("**/home");

    // From Home
    await page.getByRole("button", { name: "+ Add / Edit Hobbies" }).click();
    await expect(drawer).toBeVisible();
    await expectNoAxeViolations(page);
    await drawer.getByRole("button", { name: "Add a hobby" }).click();
    await drawer.getByRole("button", { name: "Cricket" }).click();
    await expect(drawer.getByText("Added Cricket.")).toBeVisible();
    await expect(drawer.getByTestId("hobby-row")).toHaveCount(2);

    await drawer.getByRole("button", { name: "Move Cricket up" }).click();
    await expect(drawer.getByTestId("hobby-row").first()).toContainText("Cricket");

    // Real parts: Cricket's children in the Interest Graph, shown once it is linked
    await drawer.getByTestId("hobby-row").first().getByRole("button", { name: "Go deeper" }).click();
    const part = drawer.getByRole("group", { name: "Favourite part of Cricket" }).getByRole("button").first();
    await expect(part).toBeVisible({ timeout: 150_000 });
    const name = (await part.textContent())?.trim() ?? "";
    expect(name).not.toBe("");
    await part.click();
    await expect(drawer.getByTestId("hobby-row").first()).toContainText(name);

    const amongUs = drawer.getByTestId("hobby-row").filter({ hasText: "Among Us" });
    await amongUs.getByRole("button", { name: "Remove", exact: true }).click();
    await amongUs.getByLabel("Also delete history for this hobby").check();
    await amongUs.getByRole("button", { name: "Remove Among Us" }).click();
    await expect(drawer.getByTestId("hobby-row")).toHaveCount(1);
    await expectNoAxeViolations(page);

    await drawer.getByRole("button", { name: "Close" }).click();
    await expect(page.getByTestId("home-hobbies")).not.toContainText("Among Us");
  });
});
