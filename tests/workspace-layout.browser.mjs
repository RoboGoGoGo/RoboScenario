// Read-only browser check. Uses existing Workcell runs when available.
import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";

const { chromium } = await import(
  process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || "playwright"
);
const base = process.env.ROBOSCENARIO_TEST_URL;
const out = process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/workspace-layout";
assert(base, "Set ROBOSCENARIO_TEST_URL to a running RoboScenario workspace.");
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  headless: true,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
    : {}),
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
const go = (name) =>
  page
    .getByRole("navigation", { name: "Application" })
    .getByRole("link", { name, exact: true });
const lab = (name) =>
  page
    .getByRole("navigation", { name: "Lab" })
    .getByRole("link", { name, exact: true });
const seeHome = () =>
  page.getByRole("heading", { name: "Explore scenes" }).waitFor();
const shell = () =>
  page.evaluate(() => {
    const header = document.querySelector(".top");
    const gallery = document.querySelector(".gallery").getBoundingClientRect();
    const inspector = document
      .querySelector(".inspector")
      .getBoundingClientRect();
    return {
      height: header.getBoundingClientRect().height,
      theme: getComputedStyle(document.body).backgroundColor,
      columns:
        Math.abs(gallery.right - inspector.left) < 1 &&
        gallery.width > innerWidth * 0.65 &&
        inspector.right === innerWidth,
      rows:
        Math.abs(gallery.bottom - inspector.top) < 1 &&
        gallery.height >= 146 &&
        inspector.right === innerWidth,
      contained:
        document.documentElement.scrollHeight === innerHeight &&
        document.documentElement.scrollWidth === innerWidth,
    };
  });
try {
  const data = await (await page.request.get(base + "/api/runs")).json();
  const saved = data.runs.find(
    (run) => run.kind === "generation" && run.status === "complete",
  );
  await page.goto(base);
  await seeHome();
  assert.equal(await go("Home").getAttribute("aria-current"), "page");
  assert(!(await go("Workcell").count()));
  const unbuilt = page.getByRole("region", { name: "Rooms not built yet" });
  assert.deepEqual(await unbuilt.getByRole("listitem").allTextContents(), [
    "Bedroom",
    "Laundry room",
    "Living room",
  ]);
  assert(!(await unbuilt.getByRole("link").count()));
  const previewSource = "/api/kitchen/previews/room-overview";
  if ((await page.request.get(base + previewSource)).ok()) {
    await page.locator("#kitchen-preview").waitFor();
    assert(
      await page
        .locator("#kitchen-preview")
        .evaluate((image) => image.naturalWidth > 0),
    );
  }
  await page.screenshot({ path: out + "/home.png", fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth === innerWidth,
    ),
  );
  await page.screenshot({ path: out + "/home-mobile.png", fullPage: true });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("link", { name: "Open Kitchen", exact: true }).click();
  await page.locator(".workspace").waitFor();
  assert(!(await go("Runs").count()));
  const kitchen = await shell();
  assert(kitchen.columns && kitchen.contained);
  await page.setViewportSize({ width: 390, height: 844 });
  const kitchenMobile = await shell();
  assert(kitchenMobile.rows && kitchenMobile.contained);
  await page.setViewportSize({ width: 1440, height: 900 });
  await go("Home").click();
  await seeHome();
  await page.getByRole("link", { name: "Open Workcell" }).click();
  const setup = page.getByRole("heading", { name: "Workcell setup" });
  const history = page.getByRole("heading", { name: "Run history" });
  await setup.waitFor();
  assert.deepEqual(await shell(), kitchen);
  await page.locator("#recipe").selectOption("workcell-pick-place-v1");
  await page.locator("#train-count").fill("7");
  await lab("Runs").click();
  await history.waitFor();
  assert(!(await setup.isVisible()));
  assert.equal(await lab("Runs").getAttribute("aria-current"), "page");
  assert.deepEqual(await shell(), kitchen);
  await page.goBack();
  await setup.waitFor();
  assert.equal(await page.locator("#train-count").inputValue(), "7");
  await page.screenshot({ path: out + "/workcell.png" });
  await go("Home").click();
  await page.getByRole("link", { name: "View run history" }).click();
  await history.waitFor();
  assert.match(page.url(), /\/lab#runs$/);
  await page.goto(base + "/#runs");
  await page.waitForURL("**/lab#runs");
  await history.waitFor();
  await page.goto(base + "/#workspace-area");
  await page.waitForURL("**/lab#workspace-area");
  await setup.waitFor();
  await lab("Runs").click();
  await history.waitFor();
  await page.waitForFunction(
    (count) => document.querySelectorAll("#run-list button").length === count,
    data.runs.length,
  );

  if (saved) {
    const row = page.locator("#run-list button").nth(data.runs.indexOf(saved));
    await row.click();
    await page.waitForURL((url) => url.searchParams.get("run") === saved.id);
    await page.getByRole("link", { name: "Inspect recordings" }).waitFor();
    await page.locator("#export-dataset").waitFor();
    await page.locator("#log-details summary").click();
    assert((await page.locator("#log").innerText()).length > 0);
    await page.locator("#log-details summary").click();
    await page.goto(base + "/?run=" + saved.id);
    assert.match(page.url(), /\/lab\?run=/);
    await history.waitFor();
    await page.getByRole("link", { name: "Inspect recordings" }).waitFor();
    await page.locator("#scene-camera:not(.hidden)").waitFor();
  } else if (!data.runs.length) {
    await page.getByText("No Workcell runs yet.").waitFor();
  }
  await page.screenshot({ path: out + "/runs.png" });
  await page.setViewportSize({ width: 390, height: 844 });
  assert.deepEqual(await shell(), kitchenMobile);
  for (const name of ["Home", "Kitchen"]) assert(await go(name).isVisible());
  for (const name of ["Workcell", "Runs"]) assert(await lab(name).isVisible());
  await page.screenshot({ path: out + "/runs-mobile.png" });
  await lab("Workcell").click();
  await setup.waitFor();
  await page.locator("#recipe").selectOption("workcell-program-v1");
  await page.getByRole("tab", { name: "Skill sequence", exact: true }).click();
  assert.deepEqual(await shell(), kitchenMobile);
  assert(
    await page
      .locator("#workcell-controls")
      .evaluate((panel) => panel.scrollWidth <= panel.clientWidth + 1),
    "The composer should fit the phone inspector without horizontal scrolling",
  );
  await page.locator("#generate").scrollIntoViewIfNeeded();
  assert(
    await page.locator("#generate").evaluate((button) => {
      const rect = button.getBoundingClientRect();
      return rect.top >= 0 && rect.bottom <= innerHeight;
    }),
  );
  assert.deepEqual(errors, []);
  console.log(
    "WORKSPACE_LAYOUT_PASSED",
    saved ? "with saved generation" : "without saved generation",
  );
} finally {
  await browser.close();
}
