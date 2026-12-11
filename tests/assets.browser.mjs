// Opt-in native scan integration. Point at a disposable workspace with a fresh cache.
import assert from "node:assert/strict";
const { chromium } = await import(
  process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || "playwright"
);
import { mkdir, writeFile } from "node:fs/promises";
const base = process.env.ROBOSCENARIO_TEST_URL,
  out = process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/ycb-browser-checks";
assert(base, "Set a disposable ROBOSCENARIO_TEST_URL with a fresh asset cache");
await mkdir(out, { recursive: true });
const evidence = { status: "failed", checks: [] };
const browser = await chromium.launch({
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
    : {}),
  headless: true,
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 1060 } }),
  errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const get = async (p) => (await page.request.get(base + p)).json();
async function waitJob(id, observe = false) {
  const frames = new Set(),
    stages = new Set();
  for (let i = 0; i < 1200; i++) {
    const j = await get("/api/runs/" + id);
    if (observe) {
      const { scene } = await get("/api/runs/" + id + "/scene");
      if (scene) {
        frames.add(scene.updated_at);
        if (scene.diagnostics?.scenario?.behavior_stage)
          stages.add(scene.diagnostics.scenario.behavior_stage);
      }
    }
    if (!["queued", "preparing", "running", "stopping"].includes(j.status)) {
      assert.equal(j.status, "complete", j.log);
      return { ...j, observedFrames: frames.size, observedStages: [...stages] };
    }
    await page.waitForTimeout(250);
  }
  throw Error("Job timed out");
}
async function clickJob(selector) {
  const old = new URL(page.url()).searchParams.get("run");
  await page.click(selector);
  await page.waitForURL(
    (u) => u.searchParams.get("run") && u.searchParams.get("run") !== old,
  );
  return new URL(page.url()).searchParams.get("run");
}
try {
  await page.goto(base + "/lab");
  await page.waitForFunction(
    () => document.querySelector("#target").options.length === 4,
  );
  const catalog = await get("/api/catalog");
  assert.equal(Object.keys(catalog.assets).length, 21);
  assert.equal(await page.locator("#asset-kind optgroup").count(), 3);
  await page.selectOption("#target", "ycb_lemon");
  await page.locator("#world-editor summary").click();
  await page.selectOption("#world-preset", "produce");
  await page.click("#apply-preset");
  assert.equal(await page.locator(".asset-row").count(), 3);
  await page.locator("#world-editor summary").click();
  const previewId = await clickJob("#preview");
  const preview = await waitJob(previewId);
  assert.equal(preview.scenario.target, "ycb_lemon");
  assert(preview.log.includes("[assets] Downloading"));
  assert.equal(preview.attempts, 0);
  await page.waitForFunction(
    () => document.getElementById("scene-camera").naturalWidth === 512,
  );
  await page.evaluate(() => scrollTo(0, 0));
  await page.screenshot({ path: out + "/produce-preview.png", fullPage: true });
  evidence.checks.push(
    "Fresh selected-object downloads, produce preset, textured 512px native preview and no generated dataset",
  );
  await page.fill("#train-count", "1");
  await page.fill("#validation-count", "1");
  const id = await clickJob("#generate");
  const job = await waitJob(id, true);
  assert.equal(job.summary.successful, 2, job.log);
  assert.equal(job.summary.errors, 0);
  assert(!job.log.includes("[assets] Downloading"));
  assert(
    job.observedStages.includes("release") &&
      job.observedStages.includes("carry"),
  );
  evidence.generation = {
    id,
    steps: job.summary.episodes.map((r) => r.steps),
    frames: job.observedFrames,
    stages: job.observedStages,
  };
  await page.waitForFunction(
    () => document.getElementById("scene-status").textContent === "Last frame",
  );
  await page.evaluate(() => scrollTo(0, 0));
  await page.screenshot({
    path: out + "/produce-complete.png",
    fullPage: true,
  });
  await page.reload();
  await page.waitForFunction(
    () => document.querySelector("#target").value === "ycb_lemon",
  );
  assert.equal(new URL(page.url()).searchParams.get("run"), id);
  evidence.checks.push(
    "Scanned target pick-and-place, two independent physical successes, cache reuse, release stage, report and target/URL persistence",
  );
  const report = await page.request.get(
    base + "/api/runs/" + id + "/files/report.html",
  );
  assert.equal(report.status(), 200);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("link", { name: "Workcell", exact: true }).click();
  await page.locator("#world-editor summary").click();
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({ path: out + "/phone-editor.png", fullPage: true });
  assert.deepEqual(errors, []);
  evidence.checks.push(
    "Phone scene editor without horizontal overflow or JavaScript errors",
  );
  evidence.status = "passed";
  console.log("YCB_BROWSER_PASSED", JSON.stringify(evidence));
} catch (e) {
  evidence.error = String(e);
  await page.screenshot({ path: out + "/failure.png", fullPage: true });
  throw e;
} finally {
  await writeFile(out + "/evidence.json", JSON.stringify(evidence, null, 2));
  await browser.close();
}
