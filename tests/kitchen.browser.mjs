// Opt-in local browser and native stocked-scene check.
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";

const { chromium } = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || "playwright");
const base = process.env.ROBOSCENARIO_TEST_URL;
const out = process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/kitchen-browser-check";
const uiOnly = process.env.ROBOSCENARIO_TEST_UI_ONLY === "1";
assert(base, "Start a disposable RoboScenario server and set ROBOSCENARIO_TEST_URL.");
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {}),
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
try {
  await page.goto(base);
  await page.getByRole("navigation").getByRole("link", { name: "Kitchen" }).click();
  await page.waitForURL("**/kitchen");
  await page.getByRole("heading", { name: "Cedar & Sage" }).waitFor();
  await page.waitForFunction(() => document.querySelector("#view-image").naturalWidth > 0);
  assert(await page.evaluate(() => {
    const viewport = document.querySelector(".stage").getBoundingClientRect();
    const inspector = document.querySelector(".inspector").getBoundingClientRect();
    const list = document.querySelector(".asset-scroll");
    return viewport.height > innerHeight * .7 && viewport.width > innerWidth * .65
      && Math.abs(inspector.left - viewport.right) < 2 && Math.abs(inspector.right - innerWidth) < 2
      && document.documentElement.scrollHeight <= innerHeight + 1 && list.scrollHeight > list.clientHeight;
  }), "Desktop viewport should fill the window, with an independently scrolling right sidebar");
  const fullscreen = page.getByRole("button", { name: "Full screen", exact: true });
  const fullscreenSupported = await fullscreen.isVisible();
  if (fullscreenSupported) {
    await fullscreen.click();
    await page.waitForFunction(() => document.fullscreenElement !== null);
    await page.getByRole("button", { name: "Exit full screen", exact: true }).click();
    await page.waitForFunction(() => document.fullscreenElement === null);
  }
  const scene = await (await page.request.get(base + "/api/kitchen")).json();
  const cameras = page.getByRole("group", { name: "Kitchen camera views" });
  const stations = page.getByLabel("Filter by camera view or kitchen station");
  for (const view of scene.views) {
    await cameras.getByRole("button", { name: view.label, exact: true }).click();
    const visible = await page.locator("#object-list button").evaluateAll((buttons) => buttons.map((b) => b.dataset.object));
    const expected = scene.objects.filter((item) => !view.stations.length || view.stations.includes(item.station));
    assert.deepEqual(visible, expected.map((item) => item.name), `Filter for ${view.label}`);
    assert.equal(await stations.inputValue(), view.stations.length ? `view:${view.id}` : "all");
    assert.equal(await page.locator("#object-count").textContent(),
      expected.length === scene.objects.length ? String(expected.length) : `${expected.length} of ${scene.objects.length}`);
  }
  await cameras.getByRole("button", { name: "Sink and wash-up", exact: true }).click();
  await page.waitForFunction(() => {
    const picture = document.querySelector("#view-image");
    return picture.complete && picture.naturalWidth && picture.src.includes("wash-detail");
  });
  assert.equal(await page.locator("#object-list li").count(), 4);
  await page.getByRole("searchbox").fill("sponge");
  assert.equal(await page.locator("#object-list li").count(), 1);
  await page.getByRole("searchbox").fill("");
  await stations.selectOption("day_pantry");
  assert.equal(await page.locator("#object-list li").count(), 8);
  assert.equal(await page.locator("#view-label").textContent(), "Sink and wash-up");
  await cameras.getByRole("button", { name: "Room overview", exact: true }).click();
  assert.equal(await page.locator("#object-list li").count(), scene.objects.length);
  assert.equal(scene.runtime_ready, true);
  const stored = "fridge_lower_shelf" in (scene.storage || {});
  if (stored) {
    await page.getByRole("searchbox").fill("chilled milk");
    await page.getByRole("button", { name: /chilled milk/i }).click();
    await page.waitForURL((url) => url.searchParams.get("view") === "fridge-open"
      && url.searchParams.get("object") === "chilled_milk");
    await page.waitForFunction(() => !document.querySelector("#object-pin").hidden);
    await page.screenshot({ path: out + "/kitchen-object-pin.png" });
    await page.reload();
    await page.waitForFunction(() => !document.querySelector("#object-pin").hidden);
    assert.equal(await stations.inputValue(), "all");
    assert.equal(await page.locator("#detail-name").textContent(), "chilled milk");
    await page.getByRole("button", { name: "Clear asset selection" }).click();
    assert.equal(await page.locator("#object-pin").isHidden(), true);
    await page.getByRole("searchbox").fill("");
    await stations.selectOption("view:fridge-open");
    await page.reload();
    await page.waitForFunction(() => document.querySelector("#zone-choices").value === "view:fridge-open");
    assert.equal(await page.locator("#object-list li").count(), 8);
    await page.screenshot({ path: out + "/kitchen-fridge-filter.png" });
  }
  await page.getByRole("button", { name: "Room overview" }).click();
  const assetsTab = page.getByRole("tab", { name: "Assets" });
  const checkTab = page.getByRole("tab", { name: "Scene check" });
  await assetsTab.focus();
  await page.keyboard.press("ArrowRight");
  assert.equal(await checkTab.getAttribute("aria-selected"), "true");
  await page.getByLabel("Scene seed").selectOption("1187");
  assert.equal(await page.getByRole("button", { name: "Run scene check" }).isEnabled(), true);
  let job = null;
  if (!uiOnly) {
    const reply = page.waitForResponse((response) => response.url().endsWith("/api/kitchen/checks"));
    await page.getByRole("button", { name: "Run scene check" }).click();
    const launched = await reply;
    assert.equal(launched.status(), 202, await launched.text());
    job = await launched.json();
    await page.waitForFunction(() => ["complete", "error"].includes(document.querySelector("#status-tag").dataset.state),
      { }, { timeout: 240000 });
    const receipt = await (await page.request.get(base + "/api/runs/" + job.id)).json();
    assert.equal(receipt.status, "complete", receipt.log);
    assert(receipt.summary.runs[0].items.every((item) => item.passed));
    assert(receipt.summary.runs[0].appliance_visibility.passed);
    if (stored) {
      assert(receipt.summary.runs[0].door_paths["fridge-open"].passed);
      assert(receipt.summary.runs[0].door_paths["cupboard-open"].passed);
      assert(receipt.summary.observer_pins["fridge-open"].chilled_milk.visible_pixels >= 10);
    }
    await page.waitForFunction(() => {
      const picture = document.querySelector("#view-image");
      return picture.complete && picture.naturalWidth && picture.src.includes("/checks/");
    });
    assert.equal(await page.getByRole("link", { name: "Open simulator log" }).count(), 1);
  }
  await assetsTab.click();
  assert.deepEqual(errors, []);
  await page.screenshot({ path: out + "/kitchen-desktop.png", fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => {
    const viewport = document.querySelector(".stage").getBoundingClientRect();
    const inspector = document.querySelector(".inspector").getBoundingClientRect();
    return document.documentElement.scrollWidth <= innerWidth && document.documentElement.scrollHeight <= innerHeight + 1
      && viewport.height > 200 && inspector.top >= viewport.bottom;
  }));
  await page.screenshot({ path: out + "/kitchen-mobile.png", fullPage: true });
  await writeFile(out + "/browser.json", JSON.stringify({ job: job?.id, seed: job?.seed, objects: scene.objects.length,
    cameras: scene.views.length, checked: ["navigation", "saved preview", "camera choice", "camera asset filters",
      "station override", "right asset inspector", "keyboard tabs", "mobile",
      ...(fullscreenSupported ? ["full screen toggle"] : []), ...(!uiOnly ? ["native run"] : []),
      ...(stored ? ["storage", "native-pixel object pin", "persistent object link"] : [])] }, null, 2));
} finally {
  await browser.close();
}
