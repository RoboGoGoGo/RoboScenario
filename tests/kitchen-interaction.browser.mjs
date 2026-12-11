// Opt-in native browser check. Starts one local MuJoCo fixture session.
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
const { chromium } = await import(
  process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || "playwright"
);
const base = process.env.ROBOSCENARIO_TEST_URL;
const out =
  process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/kitchen-interaction-browser";
assert(
  base,
  "Set ROBOSCENARIO_TEST_URL to a local RoboScenario with the native kitchen.",
);
await mkdir(out, { recursive: true });
const browser = await chromium.launch({
  headless: true,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
    ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE }
    : {}),
  args: ["--no-sandbox", "--disable-dev-shm-usage"],
});
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const errors = [],
  sampled = [];
page.on("pageerror", (error) => errors.push(error.message));
let session;
try {
  await page.goto(base + "/kitchen");
  await page.locator("#fixture-group summary").click();
  await page.locator('[data-part="prep-top"]').click();
  const launch = page.waitForResponse(
    (r) =>
      r.url().endsWith("/api/kitchen/interaction") &&
      r.request().method() === "POST",
    { timeout: 125000 },
  );
  await page.getByRole("button", { name: "Start live view" }).click();
  const response = await launch;
  assert.equal(response.status(), 201, await response.text());
  const start = await response.json();
  session = start.session;
  const sample = ({
    part,
    fixture,
    fraction,
    travel_m,
    angle_deg,
    stock_drift_m,
  }) =>
    sampled.push({
      part,
      fixture,
      fraction,
      travel_m,
      angle_deg,
      stock_drift_m,
    });
  sample(start);
  assert.equal(start.fixture, "drawers_prep_island_3");
  assert(start.fraction < 0.03);
  const handle = page.locator("#drawer-handle");
  const drag = async (start, amount) => {
    await handle.waitFor();
    const region = await page.locator("#interaction-frame").boundingBox();
    const box = await handle.boundingBox();
    const x = box.x + box.width / 2,
      y = box.y + box.height / 2;
    const [dx, dy] = start.drag_axis;
    const moved = page.waitForResponse((r) =>
      r.url().endsWith("/interaction/" + session),
    );
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(
      x + dx * region.width * amount,
      y + dy * region.height * amount,
    );
    await page.mouse.up();
    const partial = await (await moved).json();
    sample(partial);
    assert.notEqual(partial.image, start.image);
    return partial;
  };
  const partial = await drag(start, 0.7);
  assert(
    partial.fraction > 0.4 && partial.fraction < 0.9,
    JSON.stringify(sampled),
  );

  const change = async (key) => {
    const response = page.waitForResponse((r) =>
      r.url().endsWith("/interaction/" + session),
    );
    await page.getByRole("slider", { name: "Opening", exact: true }).press(key);
    const frame = await (await response).json();
    sample(frame);
    return frame;
  };
  const opened = await change("End");
  assert(opened.fraction > 0.95, JSON.stringify(sampled));
  await page.screenshot({ path: out + "/open.png" });
  const selectPart = async (part) => {
    const response = page.waitForResponse((r) =>
      r.url().endsWith("/interaction/" + session),
    );
    await page.locator(`[data-part="${part}"]`).click();
    const frame = await (await response).json();
    assert.equal(frame.part, part);
    assert.equal(frame.session, session);
    sample(frame);
    return frame;
  };
  for (const part of [
    "prep-middle",
    "prep-bottom",
    "fridge",
    "freezer",
    "cupboard-left",
    "cupboard-right",
  ]) {
    const selected = await selectPart(part);
    assert(selected.fraction < 0.04, JSON.stringify(sampled));
    if (part === "prep-middle") {
      assert(
        (await selectPart("prep-top")).fraction > 0.95,
        "Switching should preserve open fixtures",
      );
      await selectPart(part);
    }
    if (part === "fridge") {
      const partial = await drag(selected, 0.5);
      assert(
        partial.angle_deg > 25 && partial.angle_deg < 50,
        JSON.stringify(sampled),
      );
    }
    const open = await change("End");
    assert(open.fraction > 0.95, JSON.stringify(sampled));
    assert(open.stock_drift_m < 0.025, JSON.stringify(sampled));
    assert(
      open.handle.every((axis) => axis > 0 && axis < 1),
      `${part} handle left the camera view`,
    );
    if (["fridge", "cupboard-right"].includes(part)) {
      await page.screenshot({ path: `${out}/${part}.png` });
    }
    assert((await change("Home")).fraction < 0.04, JSON.stringify(sampled));
  }
  assert((await selectPart("prep-top")).fraction > 0.95);
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await handle.isVisible());
  const closed = await change("Home");
  assert(closed.fraction < 0.03, JSON.stringify(sampled));
  await page.screenshot({ path: out + "/mobile.png" });

  const command = async (selector) => {
    const response = page.waitForResponse((r) =>
      r.url().endsWith("/interaction/" + session),
    );
    await selector.click();
    const answer = await response;
    assert.equal(answer.status(), 200, await answer.text());
    return answer.json();
  };
  const itemButton = (id) => page.locator(`[data-object="${id}"]`);
  const action = (name) => page.getByRole("button", { name, exact: true });
  const objectFrames = [];
  const storeObject = ({
    object,
    held,
    item_position,
    item_supported,
    blocked_by,
    message,
  }) => {
    objectFrames.push({
      object,
      held,
      item_position,
      item_supported,
      blocked_by,
      message,
    });
  };
  await page.setViewportSize({ width: 1440, height: 900 });
  const lemon = await command(itemButton("lemon"));
  storeObject(lemon);
  assert.equal(lemon.object, "lemon");
  assert.equal(lemon.held, null, "Selecting must not lift an object");
  assert(lemon.item_supported);
  const bounds = await page.locator("#interaction-frame").boundingBox();
  const click = page.waitForResponse((r) =>
    r.url().endsWith("/interaction/" + session),
  );
  await page.mouse.click(
    bounds.x + bounds.width * lemon.item_pin[0],
    bounds.y + bounds.height * lemon.item_pin[1],
  );
  const hit = await (await click).json();
  assert.equal(hit.object, "lemon");
  assert.deepEqual(hit.item_position, lemon.item_position);
  const lifted = await command(action("Pick up"));
  storeObject(lifted);
  assert.equal(lifted.held, "lemon");
  assert(lifted.item_position[2] - lemon.item_position[2] > 0.1);
  await page.screenshot({ path: out + "/held.png" });
  const nudged = await command(action("Move right"));
  storeObject(nudged);
  assert(
    Math.hypot(
      ...nudged.item_position
        .slice(0, 2)
        .map((x, i) => x - lifted.item_position[i]),
    ) > 0.035,
  );
  const placed = await command(action("Place"));
  storeObject(placed);
  assert.equal(placed.held, null);
  assert(placed.item_supported);
  assert(placed.item_position[2] < lifted.item_position[2] - 0.09);
  await command(action("Pick up"));
  const dropped = await command(action("Drop"));
  storeObject(dropped);
  assert.equal(dropped.held, null);
  assert(dropped.item_supported);

  const milk = await command(itemButton("chilled_milk"));
  storeObject(milk);
  assert.equal(milk.blocked_by, "fridge");
  assert(!(await action("Pick up").isVisible()));
  const blocked = await page.request.post(
    base + "/api/kitchen/interaction/" + session,
    {
      data: { action: "pick" },
    },
  );
  assert.equal(blocked.status(), 400);
  const accessible = page.waitForResponse(
    (r) =>
      r.url().endsWith("/interaction/" + session) &&
      r.request().postDataJSON()?.object === "chilled_milk",
  );
  await action("Open fridge door first").click();
  const unblocked = await (await accessible).json();
  storeObject(unblocked);
  assert.equal(unblocked.blocked_by, null);
  assert.equal(
    unblocked.held,
    null,
    "Opening storage must not pick up its contents",
  );
  assert(
    milk.item_position.every(
      (v, i) => Math.abs(v - unblocked.item_position[i]) < 0.018,
    ),
    "Opening the door should not displace shelf stock",
  );
  const retrieved = await command(action("Pick up"));
  storeObject(retrieved);
  assert.equal(retrieved.held, "chilled_milk");
  assert(Math.hypot(...retrieved.item_position.slice(0, 2).map((v, i) => v - milk.item_position[i])) > 0.28);
  await command(action("Drop"));

  const stopped = page.waitForResponse((r) =>
    r.url().endsWith(`/interaction/${session}/stop`),
  );
  await page
    .getByRole("button", { name: "End live view", exact: true })
    .click();
  assert.equal((await stopped).status(), 204);
  const expired = await page.request.post(
    base + "/api/kitchen/interaction/" + session,
    { data: { fraction: 0.2 } },
  );
  assert.equal(expired.status(), 404);
  assert(await page.locator("#view-image").isVisible());
  assert.deepEqual(errors, []);
  await writeFile(out + "/browser.json", JSON.stringify(sampled, null, 2));
  await writeFile(out + "/objects.json", JSON.stringify(objectFrames, null, 2));
  console.log("KITCHEN_FIXTURES_BROWSER_PASSED");
} finally {
  if (session)
    await page.request.post(base + `/api/kitchen/interaction/${session}/stop`);
  await browser.close();
}
