import assert from "node:assert/strict";
const { chromium } = await import(
  process.env.PLAYWRIGHT_MODULE || "playwright"
);
import { mkdir, writeFile } from "node:fs/promises";
const output = process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/handoff-browser";
await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  headless: true,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
    : {}),
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
});
const page = await browser.newPage({
  viewport: { width: 1440, height: 1060 },
  acceptDownloads: true,
});
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const base = process.env.ROBOSCENARIO_TEST_URL,
  core = process.env.ROBOGOGOGO_REFERENCE_URL;
assert(
  base && core,
  "Set explicitly disposable RoboScenario and RoboGoGoGo browser URLs",
);
async function finished(id) {
  let last = "";
  for (let i = 0; i < 1200; i++) {
    const job = await (await page.request.get(base + "/api/runs/" + id)).json();
    if (job.status !== last) {
      console.log("STATE", id, job.status, job.message);
      last = job.status;
    }
    if (!["queued", "preparing", "running", "stopping"].includes(job.status)) {
      assert.equal(job.status, "complete", job.log);
      return job;
    }
    await page.waitForTimeout(500);
  }
  throw Error("Native job exceeded 10-minute setup budget");
}
try {
  await page.goto(base + "/lab");
  await page.locator("#recipe").selectOption("maniskill-pick-cube-v1");
  assert.match(await page.locator("#recipe-meta").innerText(), /SAPIEN/);
  let previewId = process.env.ROBOSCENARIO_PREVIEW;
  if (previewId) {
    await page.goto(base + "/lab?run=" + previewId + "#workspace-area");
    await page.locator("#recipe").selectOption("maniskill-pick-cube-v1");
  } else {
    await page.locator("#preview").click();
    await page.waitForURL(/\?run=/);
    previewId = new URL(page.url()).searchParams.get("run");
  }
  await finished(previewId);
  console.log("CHECK_PREVIEW_CAMERA");
  await page.waitForFunction(
    () => document.querySelector("#scene-camera").naturalWidth === 512,
  );
  assert.equal(await page.locator("#main-view").inputValue(), "base_camera");
  assert.equal(
    await page.locator("#wrist-camera").locator("..").locator("..").isVisible(),
    false,
  );
  await page.screenshot({ path: output + "/preview.png", fullPage: true });
  await page.locator("#train-count").fill("1");
  await page.locator("#validation-count").fill("1");
  await page.getByText("Recording settings", { exact: true }).click();
  await page.locator("#camera-size").selectOption("256");
  await page
    .getByRole("button", { name: "Generate episodes", exact: true })
    .click();
  await page.waitForFunction(
    (old) => new URL(location.href).searchParams.get("run") !== old,
    previewId,
  );
  const run = new URL(page.url()).searchParams.get("run");
  const job = await finished(run);
  assert.equal(job.summary.successful, 2);
  assert.equal(job.summary.errors, 0);
  await page
    .getByRole("button", { name: "Export dataset ZIP", exact: true })
    .waitFor();
  const downloadPromise = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Export dataset ZIP", exact: true })
    .click();
  const download = await downloadPromise;
  await download.saveAs(output + "/dataset.zip");
  await page.screenshot({ path: output + "/generated.png", fullPage: true });
  await page.goto(core + "/datasets/");
  await page
    .getByLabel("Dataset ZIP", { exact: true })
    .setInputFiles(output + "/dataset.zip");
  await page
    .getByRole("button", { name: "Import dataset", exact: true })
    .click();
  await page
    .getByRole("link", { name: "Inspect imported recordings", exact: true })
    .waitFor();
  assert.match(await page.locator("main").innerText(), /2 verified episodes/);
  assert.match(
    await page.locator("main").innerText(),
    /train: 1\/1 successful/,
  );
  assert.match(
    await page.locator("main").innerText(),
    /validation: 1\/1 successful/,
  );
  const popupPromise = page.waitForEvent("popup");
  await page
    .getByRole("link", { name: "Inspect imported recordings", exact: true })
    .click();
  const popup = await popupPromise;
  popup.on("pageerror", (e) => errors.push(e.message));
  await popup.waitForLoadState();
  await popup.screenshot({ path: output + "/inspector.png", fullPage: true });
  await popup.close();
  await page
    .getByText("Train a GoalBC baseline with RoboPolicy", { exact: true })
    .click();
  await page.screenshot({ path: output + "/imported.png", fullPage: true });
  await page.reload();
  await page
    .getByRole("link", { name: "Inspect imported recordings", exact: true })
    .waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({ path: output + "/mobile.png", fullPage: true });
  assert.deepEqual(errors, []);
  await writeFile(
    output + "/evidence.json",
    JSON.stringify(
      {
        passed: true,
        preview: previewId,
        run,
        episodes: 2,
        camera_size: 256,
        errors,
        checks: [
          "fresh managed runtime",
          "512 native preview",
          "single-camera fallback",
          "2 native teacher successes",
          "dataset browser export",
          "Core ZIP import",
          "native inspection",
          "training command",
          "reload persistence",
          "mobile overflow",
        ],
      },
      null,
      2,
    ),
  );
  console.log("HANDOFF_BROWSER_PASSED", run);
} finally {
  await browser.close();
}
