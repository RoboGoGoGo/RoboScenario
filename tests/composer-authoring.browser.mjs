import assert from "node:assert/strict";
const { chromium } = await import(
  process.env.PLAYWRIGHT_MODULE || "playwright"
);
import { mkdir } from "node:fs/promises";
const base = process.env.ROBOSCENARIO_TEST_URL;
assert(base, "Set an explicitly disposable RoboScenario URL");
const output =
  process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/composer-authoring-browser";
await mkdir(output, { recursive: true });
const b = await chromium.launch({
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
    : {}),
  headless: true,
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
});
const p = await b.newPage({ viewport: { width: 1440, height: 1050 } });
const errors = [];
p.on("pageerror", (e) => errors.push(e.message));
try {
  await p.goto(base + "/lab");
  await p.waitForFunction(
    () =>
      document.querySelector("#composer-validation")?.dataset.valid === "true",
  );
  await p.getByRole("button", { name: "Add object", exact: true }).click();
  await p.waitForFunction(
    () =>
      document.querySelector("#composer-validation").dataset.valid === "true",
  );
  assert.equal(await p.locator("#composer-items button").count(), 5);
  await p.getByRole("button", { name: "Remove object", exact: true }).click();
  await p.waitForFunction(
    () =>
      document.querySelector("#composer-validation").dataset.valid === "true",
  );
  assert.equal(await p.locator("#composer-items button").count(), 4);
  await p.getByRole("button", { name: "Add destination", exact: true }).click();
  await p.waitForFunction(
    () =>
      document.querySelector("#composer-validation").dataset.valid === "true",
  );
  assert.equal(await p.locator("#composer-items button").count(), 5);
  await p
    .getByRole("button", { name: "Remove destination", exact: true })
    .click();
  await p.waitForFunction(
    () =>
      document.querySelector("#composer-validation").dataset.valid === "true",
  );
  assert.equal(await p.locator("#composer-items button").count(), 4);
  await p
    .getByLabel("Task starter", { exact: true })
    .selectOption("shared-tray");
  await p.getByRole("button", { name: "Apply starter", exact: true }).click();
  await p.waitForFunction(
    () =>
      document.querySelector("#composer-validation").dataset.valid === "true",
  );
  await p.getByRole("tab", { name: "Skill sequence", exact: true }).click();
  assert.equal(await p.locator("[data-step]").count(), 4);
  await p.getByRole("tab", { name: "Scene", exact: true }).click();
  await p.getByRole("button", { name: "Move red block", exact: true }).click();
  const x = await p.getByLabel("Selected X", { exact: true }).inputValue();
  const node = p.getByRole("button", { name: "Move red block", exact: true });
  const box = await node.boundingBox();
  await p.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await p.mouse.down();
  await p.mouse.move(box.x + box.width / 2 + 9, box.y + box.height / 2, {
    steps: 4,
  });
  await p.mouse.up();
  await p.waitForFunction(
    () =>
      document.querySelector("#composer-validation").dataset.valid === "true",
  );
  assert.notEqual(
    await p.getByLabel("Selected X", { exact: true }).inputValue(),
    x,
  );
  await p.setViewportSize({ width: 390, height: 844 });
  assert(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  await p.screenshot({
    path: output + "/authoring-mobile.png",
    fullPage: true,
  });
  assert.deepEqual(errors, []);
  console.log("EXTRA_AUTHORING_PASSED");
} finally {
  await b.close();
}
