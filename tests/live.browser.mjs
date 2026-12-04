// Explicitly enabled real native camera/generation and cross-app design check.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { mkdir, writeFile } from "node:fs/promises";
const base = process.env.ROBOSCENARIO_TEST_URL,
  reference = process.env.ROBOGOGOGO_REFERENCE_URL,
  output = process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/live-browser-checks";
assert(
  base && reference,
  "Set disposable RoboScenario and built RoboGoGoGo reference URLs",
);
await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  headless: true,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
    : {}),
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 1060 } });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const evidence = {
  schema: "roboscenario-live-browser-v1",
  status: "failed",
  checks: [],
};
const get = async (path) => (await page.request.get(base + path)).json();
async function finished(id) {
  for (let i = 0; i < 240; i++) {
    let job = await get("/api/runs/" + id);
    if (!["queued", "preparing", "running", "stopping"].includes(job.status)) {
      assert.equal(job.status, "complete", job.log);
      return job;
    }
    await page.waitForTimeout(250);
  }
  throw Error("Run timeout");
}
const theme = () => {
  const style = getComputedStyle(document.documentElement),
    header = getComputedStyle(document.querySelector("header"));
  return {
    palette: Object.fromEntries(
      [
        "--canvas",
        "--surface-0",
        "--surface-1",
        "--surface-2",
        "--stroke",
        "--text",
        "--accent",
        "--success",
        "--danger",
        "--mono",
      ].map((k) => [
        k,
        style
          .getPropertyValue(k)
          .replace(/\s*,\s*/g, ",")
          .trim(),
      ]),
    ),
    font: style.fontFamily,
    header: { height: header.height, background: header.backgroundColor },
    fontLoaded:
      document.fonts.check('400 16px "DM Sans"') &&
      document.fonts.check('400 12px "IBM Plex Mono"'),
  };
};
try {
  await page.goto(base);
  await page
    .getByRole("heading", { name: "Robot environment", exact: true })
    .waitFor();
  await page.evaluate(async () => {
    await document.fonts.load('400 16px \"DM Sans\"');
    await document.fonts.load('400 12px \"IBM Plex Mono\"');
    await document.fonts.ready;
  });
  const scenarioTheme = await page.evaluate(theme);
  const ref = await browser.newPage({
    viewport: { width: 1440, height: 1060 },
  });
  await ref.goto(reference);
  await ref.evaluate(async () => {
    await document.fonts.load('400 16px \"DM Sans\"');
    await document.fonts.load('400 12px \"IBM Plex Mono\"');
    await document.fonts.ready;
  });
  const referenceTheme = await ref.evaluate(theme);
  await ref.close();
  assert.deepEqual(scenarioTheme, referenceTheme);
  assert(scenarioTheme.fontLoaded);
  evidence.theme = scenarioTheme;
  evidence.checks.push(
    "Identical shared palette/fonts and 64px header to built RoboGoGoGo",
  );
  await page.selectOption("#recipe", "panda-red-block-lift-v1");
  assert.equal(await page.locator("#camera-size").inputValue(), "256");
  await page
    .getByRole("button", { name: "Preview environment", exact: true })
    .click();
  await page.waitForURL(/\?run=/);
  const previewId = new URL(page.url()).searchParams.get("run");
  const preview = await finished(previewId);
  assert.equal(preview.kind, "preview");
  assert.equal(preview.attempts, 0);
  await page.locator("#scene-camera:not(.hidden)").waitFor();
  await page.locator("#wrist-camera:not(.hidden)").waitFor();
  await page.waitForFunction(
    () =>
      document.getElementById("scene-camera").naturalWidth === 512 &&
      document.getElementById("wrist-camera").naturalWidth === 512,
  );
  assert.equal(await page.locator("#scene-status").textContent(), "Preview");
  await page.screenshot({ path: output + "/preview.png", fullPage: true });
  evidence.checks.push(
    "Native two-camera environment preview before generation; no dataset attempts",
  );
  await page
    .getByRole("button", { name: "Generate episodes", exact: true })
    .waitFor();
  for (let i = 0; i < 40 && (await page.locator("#generate").isDisabled()); i++)
    await page.waitForTimeout(100);
  await page
    .getByRole("button", { name: "Generate episodes", exact: true })
    .click();
  await page.waitForURL(
    (url) =>
      url.searchParams.get("run") !== previewId && url.searchParams.has("run"),
  );
  const id = new URL(page.url()).searchParams.get("run");
  evidence.generationId = id;
  evidence.previewId = previewId;
  const frames = new Set(),
    stages = new Set();
  let sawLive = false,
    recordedDuringRun = false,
    capturedLive = false;
  for (let i = 0; i < 400; i++) {
    const job = await get("/api/runs/" + id);
    const { scene } = await get("/api/runs/" + id + "/scene");
    if (scene && job.status === "running") {
      frames.add(scene.updated_at);
      if (scene.diagnostics?.scenario?.behavior_stage)
        stages.add(scene.diagnostics.scenario.behavior_stage);
      if (scene.phase === "running") recordedDuringRun = true;
      if ((await page.locator("#scene-status").textContent()) === "Live")
        sawLive = true;
      if (scene.step > 30 && frames.size >= 12 && !capturedLive) {
        await page.screenshot({ path: output + "/live.png", fullPage: true });
        capturedLive = true;
      }
    }
    if (!["queued", "preparing", "running", "stopping"].includes(job.status)) {
      assert.equal(job.status, "complete", job.log);
      assert.equal(job.summary.errors, 0);
      assert.equal(job.summary.successful, 3);
      evidence.summary = {
        attempted: job.summary.attempted,
        successful: job.summary.successful,
        steps: job.summary.episodes.map((r) => r.steps),
        cameraSize: job.scenario.camera_size,
      };
      break;
    }
    if (i === 399) throw Error("Generation exceeded browser budget");
    await page.waitForTimeout(150);
  }
  assert(
    recordedDuringRun && sawLive,
    "Actual camera frames must arrive while generation is running",
  );
  assert(frames.size >= 15, "Expected changing live frames");
  assert(
    stages.has("approach") &&
      stages.has("close") &&
      stages.has("lift") &&
      stages.has("hold"),
  );
  await page
    .getByRole("link", { name: "Inspect recordings", exact: true })
    .waitFor();
  await page.waitForFunction(
    () => document.getElementById("scene-status").textContent === "Last frame",
  );
  await page.reload();
  await page.locator("#scene-camera:not(.hidden)").waitFor();
  await page.waitForFunction(
    () => document.getElementById("scene-camera").naturalWidth === 256,
  );
  assert.equal(new URL(page.url()).searchParams.get("run"), id);
  await page.screenshot({ path: output + "/complete.png", fullPage: true });
  evidence.checks.push(
    "Camera frames, simulation time and program stages update during native generation; final image survives reload",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page
    .getByRole("button", { name: "Open navigation", exact: true })
    .click();
  await page
    .getByRole("navigation", { name: "Application" })
    .getByRole("link", { name: "Runs", exact: true })
    .waitFor();
  await page
    .getByRole("button", { name: "Close navigation", exact: true })
    .click();
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  assert.equal(
    await page.evaluate(
      () => getComputedStyle(document.querySelector("header")).height,
    ),
    "64px",
  );
  await page.screenshot({ path: output + "/mobile.png", fullPage: true });
  evidence.checks.push(
    "Phone viewport, shared mobile navigation and no page overflow",
  );
  evidence.frames = frames.size;
  evidence.stages = [...stages];
  assert.deepEqual(errors, []);
  evidence.status = "passed";
  console.log("LIVE_BROWSER_PASSED", JSON.stringify(evidence));
} catch (e) {
  evidence.error = String(e);
  throw e;
} finally {
  await writeFile(output + "/evidence.json", JSON.stringify(evidence, null, 2));
  await browser.close();
}
