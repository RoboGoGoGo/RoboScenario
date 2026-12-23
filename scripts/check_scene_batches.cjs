// Run against make run with the same Playwright setup as check_workspace_browser.cjs.
// Supply a mixed plan in the browser so this also works with an empty workspace.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");

async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH,
    args: ["--disable-webgl", "--disable-dev-shm-usage"],
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1320, height: 860 } });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const base = "http://127.0.0.1:" + Number(process.env.PORT || 8766) + "/";
    const id = "a".repeat(64);
    const rooms = ["home_kitchen"];
    const jobs = [rooms[0], rooms[0]].map((room, i) => ({
      room,
      split: i ? "test" : "train",
      task: "lift",
      controller: "teacher",
      seed: i + 1,
    }));
    const rows = jobs.map((job, i) => ({
      i,
      text: job.room,
      robot: "mobile_panda",
      events: {},
      pairs: i ? 21 : 0,
      passed: !!i,
    }));
    // An existing saved trial opens the replay deck over the batch preview.
    await page.route("**/api/trials", (route) => route.fulfill({ json: [] }));
    await page.route("**/api/batches", (route) =>
      route.fulfill({ json: [{ id, rooms, name: "home" }] }),
    );
    await page.route("**/api/batches/*/jobs", (route) => route.fulfill({ json: jobs }));
    await page.route("**/api/batches/*/status", (route) =>
      route.fulfill({ json: { stage: "collected", rows } }),
    );
    // Use a blank image as a transport fixture. Server tests check the actual pixel values.
    await page.route("**/preview/1.jpg", (route) =>
      route.fulfill({
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="448" height="160"/>',
      }),
    );
    const panel = page.locator("#batch-panel");
    await page.goto(base + "#monitor/" + id);
    await panel.locator(".row[data-id='0']").waitFor();
    assert.equal(await page.innerText("#scene-name"), "Home kitchen");
    assert.equal(await page.inputValue("#subject"), "mobile_panda");
    assert.deepEqual(await page.locator("#tasks button").allTextContents(), [
      "Lift the mug",
      "Lift the porcelain cup",
      "Mug by grinder",
      "Porcelain cup by grinder",
      "Mug by coffee beans",
    ]);
    assert.equal(await page.locator("[data-goal]").count(), 306);
    assert.equal(await page.inputValue("#seed"), "100");
    await page.click('[data-task="cup_grinder"]');
    assert.match(await page.innerText("#criteria"), /coffee grinder/);
    assert.equal(await panel.locator("#pairs").innerText(), "21");
    assert.equal(await panel.locator(".row").count(), 2);
    await page.selectOption("#surface", "fridge");
    await page.click('[data-task="fetch_milk_right"]');
    await page.reload();
    await page.waitForSelector('[data-task="fetch_milk_right"][aria-pressed=true]');
    assert.equal(await page.inputValue("#surface"), "fridge");
    assert.equal(await page.locator("#tasks button").count(), 6);
    assert.match(await page.innerText("#criteria"), /right of the napkin dispenser/);
    await page.selectOption("#surface", "island");
    await page.click('[data-task="deliver_tomato_cup"]');
    await page.reload();
    await page.waitForSelector('[data-task="deliver_tomato_cup"][aria-pressed=true]');
    assert.equal(await page.inputValue("#surface"), "island");
    assert.equal(await page.locator("#tasks button").count(), 4);
    assert.match(await page.innerText("#criteria"), /half-turn/);
    await page.selectOption("#surface", "counter");
    await page.click('[data-task="slide_tomato"]');
    assert.match(await page.innerText("#criteria"), /one finger/);
    assert.equal(await page.locator("#tasks button").count(), 8);
    await page.selectOption("#item-one", "jar");
    await page.waitForSelector('[data-task="swap_jar"]');
    await page.selectOption("#item-two", "tin");
    await page.click('[data-task="stack_tin"]');
    assert.equal(await page.locator("#tasks button").count(), 10);
    await page.reload();
    await page.waitForSelector('[data-task="stack_tin"][aria-pressed="true"]');
    assert.equal(await page.inputValue("#surface"), "counter");
    await page.click("#focus");
    await page.click('[data-task="carry_tin"]');
    assert.equal(await page.locator("#path polygon").count(), 1);
    await page.click('[data-task="stack_tin"]');
    await page.selectOption("#item-two", "");
    await page.waitForSelector('[data-task="stack_tin"]', {state:"detached"});
    assert.equal(await page.locator("#tasks button").count(), 3);
    await page.selectOption("#surface", "board");
    await page.click('[data-task="egg_then_tomato"]');
    assert.equal(await page.locator("#tasks button").count(), 6);
    assert.match(await page.innerText("#criteria"), /egg on the right, then the tomato on the left/);
    await page.reload();
    await page.waitForSelector('[data-task="egg_then_tomato"][aria-pressed="true"]');
    assert.equal(await page.inputValue("#surface"), "board");
    await page.click("#focus");
    assert.deepEqual(await page.locator("#markers span").allTextContents(), [
      "1. Egg → right", "2. Tomato → left",
    ]);
    await page.selectOption("#item-two", "");
    await page.waitForSelector('[data-task="egg_then_tomato"]', {state:"detached"});
    assert.equal(await page.locator("#tasks button").count(), 2);
    await page.selectOption("#surface", "bowl");
    await page.waitForSelector('[data-task="lift_tomato"]');
    assert.equal(await page.locator("#tasks button").count(), 2);
    await page.selectOption("#item-two", "egg");
    await page.click('[data-task="egg_bowl"]');
    assert.match(await page.innerText("#criteria"), /inside the bowl/);
    await page.reload();
    await page.waitForSelector('[data-task="egg_bowl"][aria-pressed="true"]');
    assert.equal(await page.inputValue("#item-one"), "tomato");
    assert.equal(await page.inputValue("#item-two"), "egg");
    await page.selectOption("#item-one", "plum");
    await page.waitForSelector('[data-task="lift_plum"]');
    assert.equal(await page.locator('[data-task="lift_tomato"]').count(), 0);
    await page.selectOption("#item-two", "");
    await page.waitForSelector('[data-task="egg_bowl"]', {state:"detached"});
    if (await page.isVisible("#menu")) await page.click("#menu");
    await page.fill("#search", "drawer lime left");
    await page.click('[data-goal="open_drawer_lime_left"]');
    await page.waitForSelector('[data-task="open_drawer_lime_left"][aria-pressed="true"]');
    assert.equal(await page.inputValue("#surface"), "storage");
    await page.goto(base + "?scene=home_kitchen&task=prepare_fruit_bowl&seed=103");
    await page.waitForSelector('[data-task="prepare_fruit_bowl"][aria-pressed="true"]');
    assert.equal(await page.inputValue("#fridge-shelf"), "fruit_bowl");
    assert.equal(await page.isDisabled("#refrigerator"), true);
    assert.match(await page.innerText("#criteria"), /three separate deliveries/);
    await page.selectOption("#fridge-shelf", "breakfast_table");
    await page.waitForSelector('[data-task="prepare_breakfast"][aria-pressed="true"]');
    await page.selectOption("#fridge-shelf", "salad_bowl");
    await page.waitForSelector('[data-task="prepare_salad_bowl"][aria-pressed="true"]');
    await page.selectOption("#fridge-shelf", "fruit_sort");
    await page.waitForSelector('[data-task="sort_lime_plum_left"][aria-pressed="true"]');
    assert.equal(await page.locator("#tasks button").count(), 6);
    await page.click('[data-task="sort_apple_tomato_left"]');
    assert.match(await page.innerText("#criteria"), /apple and tomato in the left bowl/);
    await page.click("#focus");
    assert.match(await page.innerText("#markers"), /Right ·/);
    await page.selectOption("#fridge-shelf", "groceries");
    await page.waitForSelector('[data-task="fetch_milk_left"]');
    assert.equal(await page.isDisabled("#refrigerator"), false);
    await page.goto(base + "?scene=home_kitchen&task=organize_fridge_jar_right&seed=100");
    await page.waitForSelector('[data-task="organize_fridge_jar_right"][aria-pressed="true"]');
    await page.click("#focus");
    assert.equal(await page.locator("#markers span").count(), 4);
    await page.fill("#seed", "101");
    await page.locator("#seed").press("Tab");
    await page.waitForFunction(() => new URL(location.href).searchParams.get("seed") === "101");
    await page.click('[data-task="organize_fridge_tin_left"]');
    assert.equal(await page.inputValue("#seed"), "101");
    assert.equal(await page.locator("#markers span").count(), 4);
    await page.selectOption("#storage-route", "bus_fridge");
    await page.waitForSelector('[data-task="bus_fridge_jar_left"]');
    assert.match(await page.innerText("#criteria"), /dining table/);
    await page.goto(base + "?scene=robot_cafe&task=tray_service_robot.dock");
    await page.waitForSelector('[data-task="lift_mug"]');
    assert.equal(new URL(page.url()).searchParams.get("scene"), "home_kitchen");
    assert.deepEqual(errors, []);
    console.log("Home Kitchen task search, matched batch views, setups and bookmark fallback passed.");
  } finally {
    await browser.close();
  }
}
main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
