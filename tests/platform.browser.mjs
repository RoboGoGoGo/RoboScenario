import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
const { chromium } = await import(
  process.env.PLAYWRIGHT_MODULE || "playwright"
);
const base = process.env.ROBOSCENARIO_TEST_URL;
assert(base, "Set an explicitly disposable platform workspace URL");
const output = process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/platform-browser";
await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  headless: true,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
    : {}),
  args: ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
});
const page = await browser.newPage({
  viewport: { width: 1440, height: 1080 },
  acceptDownloads: true,
});
page.setDefaultTimeout(30000);
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
const get = async (path) => (await page.request.get(base + path)).json();
async function finished(id) {
  let previous = "";
  for (let i = 0; i < 1500; i++) {
    const job = await get("/api/runs/" + id);
    if (job.status !== previous) {
      console.log("STATE", id, job.status);
      previous = job.status;
    }
    if (!["queued", "preparing", "running", "stopping"].includes(job.status)) {
      assert.equal(job.status, "complete", job.log);
      return job;
    }
    await page.waitForTimeout(500);
  }
  throw Error("Platform job exceeded acceptance budget");
}
try {
  const registry = await get("/api/components");
  assert.equal(registry.components.length, 70);
  assert.equal(registry.providers.length, 2);
  await page.goto(base + "/lab");
  await page.locator("#recipe").selectOption("example-reach-sort-push");
  await page.waitForFunction(
    () => document.querySelector("#component-status").dataset.valid === "true",
  );
  await page.getByRole("tab", { name: "Skill sequence", exact: true }).click();
  assert.equal(await page.locator("[data-step]").count(), 4);
  await page.getByRole("tab", { name: "Variation", exact: true }).click();
  await page.getByLabel("Task layout seed", { exact: true }).fill("8");
  await page.getByLabel("Task layout seed", { exact: true }).press("Tab");
  await page.locator("#train-count").fill("1");
  await page.locator("#validation-count").fill("1");
  await page.waitForFunction(
    () => document.querySelector("#component-status").dataset.valid === "true",
  );
  const downloadPromise = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Save scenario JSON", exact: true })
    .click();
  await (await downloadPromise).saveAs(output + "/scenario.json");
  const saved = JSON.parse(await readFile(output + "/scenario.json", "utf8"));
  assert.equal(saved.schema, "roboscenario-generation-v1");
  assert.deepEqual(saved.train_seeds, [8]);
  assert.deepEqual(saved.validation_seeds, [100008]);
  assert.equal(saved.composition.task.id, "example/tasks/reach-sort-push");
  assert.equal(saved.resolution_lock.providers.length, 2);
  await page
    .locator("#component-file")
    .setInputFiles(output + "/scenario.json");
  await page.waitForFunction(
    () => document.querySelector("#component-status").dataset.valid === "true",
  );
  assert.equal(
    await page.locator("#recipe").inputValue(),
    "example-reach-sort-push",
  );
  assert.equal(
    await page.getByLabel("Task layout seed", { exact: true }).inputValue(),
    "8",
  );
  await page.screenshot({ path: output + "/components.png", fullPage: true });
  let preview = process.env.ROBOSCENARIO_PLATFORM_PREVIEW;
  let run = process.env.ROBOSCENARIO_PLATFORM_RUN;
  if (!preview) {
    await page
      .getByRole("button", { name: "Preview environment", exact: true })
      .click();
    await page.waitForURL(/\?run=/);
    preview = new URL(page.url()).searchParams.get("run");
  } else await page.goto(base + "/lab?run=" + preview + "#workspace-area");
  await finished(preview);
  await page.waitForFunction(
    () => document.querySelector("#scene-camera").naturalWidth === 512,
  );
  if (!run) {
    await page
      .getByRole("button", { name: "Generate episodes", exact: true })
      .click();
    await page.waitForFunction(
      (previous) => new URL(location.href).searchParams.get("run") !== previous,
      preview,
    );
    run = new URL(page.url()).searchParams.get("run");
  } else await page.goto(base + "/lab?run=" + run);
  const job = await finished(run);
  assert.equal(job.summary.successful, 2, job.log);
  assert.equal(job.summary.errors, 0);
  await page.waitForFunction(
    () => document.querySelector("#run-status").textContent === "Finished",
  );
  const scene = await get("/api/runs/" + run + "/scene");
  assert.equal(scene.scene.diagnostics.task.success, true);
  await page.screenshot({ path: output + "/complete.png", fullPage: true });
  const zipPromise = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Export dataset ZIP", exact: true })
    .click();
  await (await zipPromise).saveAs(output + "/dataset.zip");
  await page
    .getByRole("button", { name: "Use this scene", exact: true })
    .click();
  await page.waitForFunction(
    () => document.querySelector("#component-status").dataset.valid === "true",
  );
  assert.equal(
    await page.locator("#recipe").inputValue(),
    "example-reach-sort-push",
  );
  await page.waitForFunction(
    () =>
      !document.querySelector("#reuse-scene").disabled &&
      document.querySelector("#train-count").value === "1" &&
      document.querySelector("#component-status").dataset.valid === "true",
  );
  assert.equal(await page.locator("#train-count").inputValue(), "1");
  assert.equal(await page.locator("#validation-count").inputValue(), "1");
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
        preview,
        run,
        components: 70,
        providers: 2,
        episodes: 2,
        errors,
        checks: [
          "installed provider discovery",
          "component selection",
          "portable generation JSON save/load",
          "native managed runtime with provider",
          "512 preview",
          "2 successful independent task outcomes",
          "complete-run status",
          "dataset ZIP export",
          "reuse authored scenario",
          "phone layout",
        ],
      },
      null,
      2,
    ),
  );
  console.log("PLATFORM_BROWSER_PASSED", run);
} finally {
  await browser.close();
}
