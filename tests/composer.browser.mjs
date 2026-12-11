import assert from "node:assert/strict";
const { chromium } = await import(
  process.env.PLAYWRIGHT_MODULE || "playwright"
);
import { mkdir, writeFile, readFile } from "node:fs/promises";
const base = process.env.ROBOSCENARIO_TEST_URL;
assert(base, "Set an explicitly disposable RoboScenario browser URL");
const out = process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/composer-browser";
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  headless: true,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
    : {}),
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
});
const page = await browser.newPage({
  viewport: { width: 1440, height: 1080 },
  acceptDownloads: true,
});
page.setDefaultTimeout(30000);
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const get = async (path) => (await page.request.get(base + path)).json();
async function finished(id) {
  for (let i = 0; i < 900; i++) {
    const j = await get("/api/runs/" + id);
    if (!["queued", "preparing", "running", "stopping"].includes(j.status)) {
      assert.equal(j.status, "complete", j.log);
      return j;
    }
    if (i % 30 === 0) console.log("STATUS", id, j.status);
    await page.waitForTimeout(500);
  }
  throw Error("Native setup/generation exceeded test budget");
}
try {
  await page.goto(base + "/lab");
  assert.equal(
    (await get("/api/app")).api_revision,
    "roboscenario-platform-v7",
  );
  await page.waitForFunction(
    () =>
      document.querySelector("#composer-validation")?.dataset.valid === "true",
  );
  assert.equal(
    await page.locator("#recipe").inputValue(),
    "workcell-program-v1",
  );
  await page.screenshot({ path: out + "/scene.png", fullPage: true });
  await page
    .getByRole("button", { name: "Move red block", exact: true })
    .focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowLeft");
  await page.waitForFunction(
    () =>
      document.querySelector("#composer-validation").dataset.valid === "true",
  );
  await page.getByRole("tab", { name: "Skill sequence", exact: true }).click();
  await page
    .getByRole("button", { name: "Move step 2 up", exact: true })
    .click();
  await page.waitForFunction(
    () =>
      document.querySelector("#composer-validation").dataset.valid === "false",
  );
  assert(await page.locator("#preview").isDisabled());
  assert.match(
    await page.locator("#composer-validation").innerText(),
    /place step must follow/i,
  );
  await page
    .getByRole("button", { name: "Move step 1 down", exact: true })
    .click();
  await page.waitForFunction(
    () =>
      document.querySelector("#composer-validation").dataset.valid === "true",
  );
  await page.screenshot({ path: out + "/program.png", fullPage: true });
  await page.getByRole("tab", { name: "Variation", exact: true }).click();
  await page.getByLabel("Object mass ± %", { exact: true }).fill("20");
  await page.getByLabel("Object mass ± %", { exact: true }).press("Tab");
  await page
    .getByLabel("Task workspace", { exact: true })
    .selectOption("warehouse");
  await page.getByLabel("Task layout seed", { exact: true }).fill("7");
  await page.getByLabel("Task layout seed", { exact: true }).press("Tab");
  await page.waitForFunction(
    () =>
      document.querySelector("#composer-validation").dataset.valid === "true",
  );
  const downloadPromise = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Save program JSON", exact: true })
    .click();
  const download = await downloadPromise;
  await download.saveAs(out + "/program.json");
  const saved = JSON.parse(await readFile(out + "/program.json", "utf8"));
  assert.equal(saved.room, "warehouse");
  assert.equal(saved.variation.mass, 0.2);
  await page.locator("#composer-file").setInputFiles(out + "/program.json");
  await page.waitForFunction(
    () =>
      document.querySelector("#composer-validation").dataset.valid === "true",
  );
  await page.reload();
  await page.waitForFunction(
    () =>
      document.querySelector("#composer-validation")?.dataset.valid === "true",
  );
  await page.getByRole("tab", { name: "Variation", exact: true }).click();
  assert.equal(
    await page.getByLabel("Object mass ± %", { exact: true }).inputValue(),
    "20",
  );
  await page
    .getByRole("button", { name: "Preview environment", exact: true })
    .click();
  await page.waitForURL(/\?run=/);
  const preview = new URL(page.url()).searchParams.get("run");
  console.log("PREVIEW", preview);
  await writeFile(out + "/preview.json", JSON.stringify({ id: preview }));
  await finished(preview);
  await page.waitForFunction(
    () => document.querySelector("#scene-camera").naturalWidth === 512,
  );
  await page.screenshot({ path: out + "/preview.png", fullPage: true });
  await page.locator("#train-count").fill("1");
  await page.locator("#validation-count").fill("1");
  await page
    .getByRole("button", { name: "Generate episodes", exact: true })
    .click();
  await page.waitForFunction(
    (id) => new URL(location.href).searchParams.get("run") !== id,
    preview,
  );
  const run = new URL(page.url()).searchParams.get("run");
  console.log("GENERATION", run);
  await writeFile(out + "/run.json", JSON.stringify({ id: run }));
  const job = await finished(run);
  assert.equal(job.summary.successful, 2, job.log);
  assert.equal(job.summary.errors, 0);
  const data = await get("/api/runs/" + run + "/scene");
  assert.equal(data.scene.diagnostics.scenario.program_step, 3);
  await page.waitForFunction(
    () => document.querySelector("#run-status").textContent === "Finished",
  );
  await page.screenshot({ path: out + "/complete.png", fullPage: true });
  const bundlePromise = page.waitForEvent("download");
  await page
    .getByRole("button", { name: "Export dataset ZIP", exact: true })
    .click();
  await (await bundlePromise).saveAs(out + "/dataset.zip");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("link", { name: "Workcell", exact: true }).click();
  await page.getByRole("tab", { name: "Scene", exact: true }).click();
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.screenshot({ path: out + "/mobile.png", fullPage: true });
  assert.deepEqual(errors, []);
  await writeFile(
    out + "/evidence.json",
    JSON.stringify(
      {
        passed: true,
        preview,
        run,
        errors,
        checks: [
          "keyboard editing",
          "ordered-skill validation",
          "blocked invalid execution",
          "variation persistence",
          "JSON roundtrip",
          "native 512 preview",
          "2 native composed episodes",
          "live skill progress",
          "dataset export",
          "phone layout",
        ],
      },
      null,
      2,
    ),
  );
  console.log("COMPOSER_BROWSER_PASSED");
} finally {
  await browser.close();
}
