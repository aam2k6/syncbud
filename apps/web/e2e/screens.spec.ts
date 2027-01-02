// Screenshots of the key screens for design review and docs/demos/M2.md (not a test gate).
// Run: SCREENSHOT_DIR=<dir> pnpm exec playwright test e2e/screens.spec.ts
import { devices, expect, test } from "@playwright/test";
import codeLesson from "./fixtures/code-lesson.json" with { type: "json" };
import { next, skip, startFresh } from "./helpers";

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
        await page.evaluate(() => window.scrollTo(0, 0));
        await shot("3-favourites");
        await page.getByLabel("Search for any hobby").fill("kite");
        await expect(page.getByTestId("search-results").getByText("Kitesurfing")).toBeVisible();
        await page.evaluate(() => window.scrollTo(0, 0));
        await shot("3-favourites-search");
        await page.getByLabel("Search for any hobby").fill("");
        await next(page);
        await expect(page.getByTestId("step-versus")).toBeVisible();
        await shot("4-versus");
        for (let i = 0; i < 3; i++) await page.getByTestId("step-versus").getByRole("button").first().click();
        await expect(page.getByTestId("step-preview")).toBeVisible();
        await shot("5-preview");
        await page.getByRole("button", { name: "Start" }).click();
        await page.waitForURL("**/aims/**");
        // The waiting page: recorded replies finish the map at once, so show the same page as
        // it looks mid-build (map still compiling, one progress event on the stream).
        const aimId = new URL(page.url()).pathname.split("/").pop()!;
        await page.route("**/v1/aims/*/map", async (route) => {
          const res = await route.fetch();
          const body = await res.json();
          body.aim.status = "compiling";
          await route.fulfill({ response: res, json: body });
        });
        const progress = { aim_id: aimId, stage: "validate", message: "Checking the map", concepts_so_far: 7 };
        const sse = [
          { type: "CUSTOM", name: "syncbud.stream_ready", value: {} },
          { type: "CUSTOM", name: "syncbud.compile_progress", value: progress },
        ];
        await page.route("**/v1/stream?*", (route) =>
          route.fulfill({
            status: 200,
            headers: { "content-type": "text/event-stream", "cache-control": "no-cache" },
            body: sse.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""),
          }),
        );
        await page.reload();
        await expect(page.getByTestId("compile-progress")).toBeVisible();
        await expect(page.getByText("Checking the map").first()).toBeVisible();
        await shot("6-aim-waiting");
        await page.unroute("**/v1/aims/*/map");
        await page.unroute("**/v1/stream?*");
        await page.reload();
        // The map shot needs a recorded compile of this aim; without one, go on to Home.
        const mapReady = await page
          .getByTestId("start-here")
          .waitFor({ timeout: 60_000 })
          .then(() => true)
          .catch(() => false);
        if (mapReady) {
          await shot("6-aim-map");
          // The same map with its last concept still being made, and the notice after tapping it.
          await page.route("**/v1/aims/*/map", async (route) => {
            const res = await route.fetch();
            const body = await res.json();
            body.aim.status = "partial";
            const pending = (o: unknown): void => {
              if (Array.isArray(o)) o.forEach(pending);
              else if (o && typeof o === "object")
                for (const [k, v] of Object.entries(o)) {
                  if (k === "nodes" && Array.isArray(v) && v.length) {
                    const last = v[v.length - 1];
                    last.state = "pending";
                    for (const c of body.concepts) if (c.node_id === last.id) c.state = "preparing";
                  }
                  else pending(v);
                }
            };
            pending(body.a2ui);
            await route.fulfill({ response: res, json: body });
          });
          await page.reload();
          await page.getByTestId("concept-list").getByRole("button", { name: /Being prepared/ }).click();
          await expect(page.getByTestId("preparing-notice")).toBeInViewport();
          await shot("6-aim-map-preparing");
          await page.unroute("**/v1/aims/*/map");
        }
        await page.goto("/home");
        await expect(page.getByTestId("home-hobbies")).toBeVisible();
        await shot("7-home");
        await page.getByRole("button", { name: /Add \/ Edit Hobbies/ }).first().click();
        await shot("8-drawer");
      });
      test("worked examples", async ({ page }) => {
        test.setTimeout(4 * 60_000);
        const shot = async (name: string, fullPage = false) => {
          await page.waitForTimeout(600);
          await page.screenshot({ path: `${dir}/${name}-${device}-${scheme}.png`, fullPage });
        };
        await startFresh(page);
        await page.getByRole("button", { name: "Decide later" }).click();
        await skip(page);
        await page.getByLabel(/Teach me plain/).check();
        await next(page);
        await page.getByRole("button", { name: "Start" }).click();
        await page.waitForURL("**/home");
        await page.getByTestId("aim-input").fill("Bayes' theorem");
        await page.getByRole("button", { name: "Build my map" }).click();
        await page.waitForURL("**/aims/**");
        await expect(page.getByTestId("start-here")).toBeVisible({ timeout: 2 * 60_000 });
        const token = await page.evaluate(() => window.localStorage.getItem("syncbud.guestToken"));
        const aimId = page.url().split("/aims/")[1]!.split(/[?#]/)[0]!;
        const api = process.env.E2E_API_URL ?? "http://localhost:8000";
        const res = await page.request.get(`${api}/v1/aims/${aimId}/map`, { headers: { Authorization: `Bearer ${token}` } });
        const { concepts } = (await res.json()) as { concepts: { concept_id: string; oracle: string }[] };
        const maths = concepts.find((c) => c.oracle === "math")!;
        await page.goto(`/concepts/${maths.concept_id}`);
        await expect(page.getByTestId("prediction")).toBeVisible();
        await shot("9-maths-open");
        await shot("9-maths-open-full", true);
        await page.getByTestId("prediction").getByRole("textbox").fill("-9");
        await page.getByTestId("prediction").getByRole("button", { name: "Check" }).click();
        await expect(page.getByTestId("prediction-result")).toHaveCount(1);
        await shot("9-maths-one-answered");
        await page.getByRole("button", { name: "Show me" }).click();
        await expect(page.getByTestId("teach-next")).toBeVisible();
        await shot("9-maths-done-full", true);
        await page.getByRole("button", { name: "Let me try" }).click();
        await expect(page.getByTestId("scenario-card")).toBeVisible();
        await shot("9-maths-question");
        // the recorded maps have no code concept: a code lesson as the server renders it
        for (const [k, view] of codeLesson.entries()) {
          await page.route("**/v1/concepts/*/start", (route) => route.fulfill({ json: view }));
          await page.goto("/concepts/00000000-0000-0000-0000-000000000002");
          await expect(page.getByTestId("timeline")).toBeVisible();
          await shot(`10-code-${k}-full`, true);
          await page.unroute("**/v1/concepts/*/start");
        }
      });
    });
  }
}
