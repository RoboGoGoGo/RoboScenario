// Opt-in real browser + native generation check. Uses a disposable workspace.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { writeFile, mkdir } from "node:fs/promises";
import { join } from "node:path";
const base = process.env.ROBOSCENARIO_TEST_URL;
assert(base, "Set ROBOSCENARIO_TEST_URL to a disposable running workspace");
const output = process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/browser-checks";
await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  headless: true,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
    : {}),
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
});
const page = await browser.newPage({ viewport: { width: 1400, height: 1000 } });
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
try {
  await page.goto(base);
  await page
    .getByRole("heading", { name: "Program a task. Generate experience." })
    .waitFor();
  await page.getByLabel("No generation running", { exact: true }).waitFor();
  await page.screenshot({ path: join(output, "desktop.png"), fullPage: true });
  let id = process.env.ROBOSCENARIO_TEST_RUN;
  if (!id) {
    await page
      .getByRole("button", { name: "Generate episodes", exact: true })
      .click();
    await page.waitForURL(/\?run=/);
    id = new URL(page.url()).searchParams.get("run");
  } else {
    await page.goto(base + "/?run=" + encodeURIComponent(id));
  }
  console.log("GENERATION_JOB", id);
  await writeFile(join(output, "job.json"), JSON.stringify({ id }));
  for (let i = 0; i < 360; i++) {
    const job = await (await page.request.get(`${base}/api/runs/${id}`)).json();
    if (
      ["complete", "error", "cancelled", "interrupted"].includes(job.status)
    ) {
      console.log(
        "FINISHED",
        JSON.stringify({
          status: job.status,
          message: job.message,
          summary: job.summary,
        }),
      );
      assert.equal(job.status, "complete", job.log);
      assert.equal(job.summary.successful, 3, job.log);
      assert.equal(job.summary.errors, 0);
      break;
    }
    if (i % 10 === 0) console.log("STATUS", job.status);
    if (i === 359) throw Error("Generation exceeded test time budget");
    await page.waitForTimeout(1000);
  }
  await page.getByRole("link", { name: "Inspect recordings" }).waitFor();
  const report = await page.request.get(
    `${base}/api/runs/${id}/files/report.html`,
  );
  assert.equal(report.status(), 200);
  assert.match(await report.text(), /robogogogo/i);
  await page.screenshot({ path: join(output, "complete.png"), fullPage: true });
  await page.reload();
  await page.getByRole("link", { name: "Inspect recordings" }).waitFor();
  assert.equal(new URL(page.url()).searchParams.get("run"), id);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: join(output, "mobile.png"), fullPage: true });
  assert.equal(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
    true,
  );
  assert.deepEqual(errors, []);
  console.log("BROWSER_CHECKS_PASSED");
} finally {
  await browser.close();
}
