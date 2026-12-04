// Opt-in complete native workcell/browser qualification. Use a disposable workspace.
import assert from "node:assert/strict";
const { chromium } = await import(
  process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || "playwright"
);
import { mkdir, writeFile, readFile } from "node:fs/promises";
const base = process.env.ROBOSCENARIO_TEST_URL,
  out = process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/workcell-browser-checks";
assert(base, "Set a disposable ROBOSCENARIO_TEST_URL");
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
    : {}),
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 1060 } }),
  errors = [],
  evidence = {
    schema: "roboscenario-workcell-browser-v1",
    status: "failed",
    checks: [],
  };
page.on("pageerror", (e) => errors.push(e.message));
const get = async (path) => (await page.request.get(base + path)).json();
async function finish(id, live = false) {
  let frames = new Set(),
    stages = new Set();
  for (let i = 0; i < 800; i++) {
    let j = await get("/api/runs/" + id);
    const { scene } = await get("/api/runs/" + id + "/scene");
    if (scene) {
      frames.add(scene.updated_at);
      if (scene.diagnostics?.scenario?.behavior_stage)
        stages.add(scene.diagnostics.scenario.behavior_stage);
    }
    if (!["queued", "preparing", "running", "stopping"].includes(j.status)) {
      assert.equal(j.status, "complete", j.log);
      return { ...j, observedFrames: frames.size, observedStages: [...stages] };
    }
    await page.waitForTimeout(250);
  }
  throw Error("Timed out waiting for " + id);
}
async function clickRun(button) {
  const old = new URL(page.url()).searchParams.get("run");
  await page.click(button);
  await page.waitForURL(
    (url) => url.searchParams.has("run") && url.searchParams.get("run") !== old,
  );
  return new URL(page.url()).searchParams.get("run");
}
try {
  await page.goto(base);
  await page.waitForFunction(
    () => document.querySelector("#recipe").options.length === 3,
  );
  assert.equal(await page.locator("#world-editor").getAttribute("open"), null);
  await page.locator("#world-editor summary").click();
  await page.selectOption("#recipe", "dual-panda-pot-lift-v1");
  await page.selectOption("#asset-kind", "milk");
  await page.click("#add-asset");
  assert.equal(await page.locator(".asset-row").count(), 4);
  const row = page.locator(".asset-row").last();
  await row.locator("[data-field=mass]").fill(".12");
  await row.locator("[data-field=mass]").dispatchEvent("change");
  const prop = page.locator('#world-map [data-asset="3"]');
  await prop.focus();
  await page.keyboard.press("ArrowDown");
  // Exercise pointer dragging, then validate the exact browser draft via its saved JSON.
  const box = await prop.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2 + 3, {
    steps: 3,
  });
  await page.mouse.up();
  const saved = page.waitForEvent("download");
  await page.click("#download-world");
  const dl = await saved;
  await dl.saveAs(out + "/world.json");
  const savedWorld = JSON.parse(await readFile(out + "/world.json", "utf8"));
  assert.equal(savedWorld.objects.length, 4);
  assert.equal(savedWorld.objects[3].mass, 0.12);
  const valid = await page.request.post(base + "/api/world/validate", {
    data: savedWorld,
  });
  assert.equal(valid.status(), 200, await valid.text());
  await page.setInputFiles("#world-file", out + "/world.json");
  await page.waitForFunction(
    () => document.getElementById("world-file").value === "",
  );
  assert.equal(await page.locator(".asset-row").count(), 4);
  assert(
    await page
      .locator("#error")
      .evaluate((e) => e.classList.contains("hidden")),
  );
  evidence.checks.push(
    "Asset palette, native mass, keyboard/pointer placement, world JSON save/load and server validation",
  );
  await page.locator("#world-editor summary").click();
  await page.evaluate(() => scrollTo(0, 0));
  const previewId = await clickRun("#preview");
  const preview = await finish(previewId);
  assert.equal(preview.scenario.camera_size, 512);
  assert.equal(preview.attempts, 0);
  await page.waitForFunction(
    () => document.getElementById("scene-camera").naturalWidth === 512,
  );
  await page.selectOption("#detail-view", "robot1_eye_in_hand");
  await page.waitForTimeout(400);
  await page.evaluate(() => scrollTo(0, 0));
  await page.screenshot({ path: out + "/dual-world.png", fullPage: true });
  evidence.checks.push(
    "512px native dual-arm overview and second wrist camera; preview creates no episodes",
  );
  await page.fill("#train-count", "1");
  await page.fill("#validation-count", "1");
  const dualId = await clickRun("#generate");
  const dual = await finish(dualId, true);
  assert.equal(dual.summary.successful, 2, dual.log);
  assert.equal(dual.summary.errors, 0);
  assert(dual.observedFrames > 10);
  assert(
    dual.observedStages.includes("close") &&
      dual.observedStages.includes("lift"),
  );
  evidence.dual = {
    id: dualId,
    steps: dual.summary.episodes.map((r) => r.steps),
    observedFrames: dual.observedFrames,
    stages: dual.observedStages,
  };
  await page.waitForFunction(
    () => document.getElementById("scene-status").textContent === "Last frame",
  );
  await page.evaluate(() => scrollTo(0, 0));
  await page.screenshot({ path: out + "/dual-complete.png", fullPage: true });
  await page.reload();
  await page.waitForFunction(
    () => document.getElementById("scene-camera").naturalWidth === 256,
  );
  assert.equal(new URL(page.url()).searchParams.get("run"), dualId);
  assert.equal(
    (await get("/api/runs/" + dualId)).scenario.world.objects.length,
    4,
  );
  evidence.checks.push(
    "Live two-arm native generation and recording, both independent physical successes, final frame and URL retained after reload",
  );
  await page.selectOption("#recipe", "workcell-pick-place-v1");
  await page.fill("#train-count", "1");
  await page.fill("#validation-count", "1");
  const singleId = await clickRun("#generate");
  const single = await finish(singleId, true);
  assert.equal(single.summary.successful, 2, single.log);
  assert.equal(single.summary.errors, 0);
  assert(
    single.observedStages.includes("carry") &&
      single.observedStages.includes("release"),
  );
  evidence.single = {
    id: singleId,
    steps: single.summary.episodes.map((r) => r.steps),
    observedFrames: single.observedFrames,
    stages: single.observedStages,
  };
  const report = await page.request.get(
    base + "/api/runs/" + singleId + "/files/report.html",
  );
  assert.equal(report.status(), 200);
  const before = (await get("/api/runs")).runs.length;
  const rejected = await page.request.post(base + "/api/preview", {
    data: {
      world: {
        objects: [
          { id: "invalid", kind: "block", color: "red", position: [0, 0] },
        ],
      },
    },
  });
  assert.equal(rejected.status(), 400);
  assert.equal((await get("/api/runs")).runs.length, before);
  evidence.checks.push(
    "Single-arm pick/transport/release completes; report served; invalid overlapping world creates no run",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => scrollTo(0, 0));
  await page
    .getByRole("button", { name: "Open navigation", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Close navigation", exact: true })
    .click();
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({ path: out + "/phone.png", fullPage: true });
  assert.deepEqual(errors, []);
  evidence.checks.push(
    "Phone navigation, no horizontal overflow and no JavaScript errors",
  );
  evidence.status = "passed";
  console.log("WORKCELL_BROWSER_PASSED", JSON.stringify(evidence));
} catch (e) {
  evidence.error = String(e);
  await page.screenshot({ path: out + "/failure.png", fullPage: true });
  throw e;
} finally {
  await writeFile(out + "/evidence.json", JSON.stringify(evidence, null, 2));
  await browser.close();
}
