// Run after make vla. Uses playwright-core with Chrome or Chromium.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");

async function checkReplay(page, base, scene, task) {
  const url = new URL(base);
  url.search = new URLSearchParams({ scene, task, mode: "vla" });
  const ready = () => page.waitForSelector("#channels[aria-busy=false] .sensor");
  await page.goto(url.href);
  await ready();
  const params = new URL(page.url()).searchParams;
  assert.equal(params.get("scene"), scene);
  assert.equal(params.get("task"), task);
  assert.equal(params.get("mode"), "vla");
  const id = params.get("trial");
  const response = await page.request.get(base + "api/trials/" + id);
  const data = await response.json();
  assert.equal(data.id, id);
  assert.equal(await page.textContent("#pair p"), data.instruction);
  const index = Math.floor((data.frames.length - 1) / 2);
  const tick = data.frames[index];
  await page.locator("#seek").evaluate((e, n) => {
    e.value = n;
    e.dispatchEvent(new Event("input"));
  }, index);
  await ready();
  const expected = (tick / data.hz).toFixed(3) + " s";
  assert.equal(await page.textContent("#frame"), expected);
  const values = await page.locator("#pair tr:nth-child(2) td").allTextContents();
  assert.deepEqual(values, [String(tick), ...data.commands[tick].map((x) => x.toFixed(4))]);
  assert.equal(await page.getAttribute("#vla", "href"), "/api/trials/" + id + "/vla.zip");
  for (const mode of ["compare", "demo", "policy"]) {
    await page.locator("[data-view=" + mode + "]").evaluate((e) => e.click());
    await ready();
    assert.equal(await page.textContent("#frame"), expected);
    if (mode !== "policy")
      assert.equal(await page.locator("canvas.studio").first().getAttribute("width"), "1920");
  }
  for (const channel of data.channels) {
    if (!channel.endsWith("_range_m") && !channel.endsWith("_rgb")) continue;
    const name = channel.replace(/_(range_m|rgb)$/, "");
    const section = page.locator('[data-stream="' + name + '"]');
    if (await page.isVisible("#stream")) await page.selectOption("#stream", name);
    assert(await section.locator("canvas").isVisible());
    if (channel.endsWith("_rgb")) {
      await section.locator("[data-mode=depth]").evaluate((e) => e.click());
      await section.locator("[data-mode=instance]").evaluate((e) => e.click());
    }
  }
  if (task.startsWith("lift")) {
    await page.reload();
    await ready();
    assert.equal(new URL(page.url()).searchParams.get("trial"), id);
    assert.equal(await page.textContent("#frame"), expected);
  }
  console.log("ok", scene, task, id);
}

async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH,
    args: ["--disable-webgl", "--disable-dev-shm-usage"],
  });
  const errors = [];
  try {
    const base = "http://127.0.0.1:" + Number(process.env.PORT || 8766) + "/";
    const page = await browser.newPage();
    const queue = [];
    const scenes = await (await page.request.get(base + "api/scenes")).json();
    let count = 0;
    for (const scene of scenes) {
      if (process.argv.length > 2 && !process.argv.slice(2).includes(scene.id)) continue;
      const { tasks } = await (await page.request.get(base + "api/scenes/" + scene.id)).json();
      for (const task of tasks) queue.push([scene.id, task.id]);
    }
    async function worker() {
      const page = await browser.newPage({ viewport: { width: 1380, height: 920 } });
      page.on("pageerror", (error) => errors.push(error.message));
      while (queue.length) {
        const [scene, task] = queue.shift();
        try {
          await checkReplay(page, base, scene, task);
          count++;
        } catch (error) {
          console.error(scene, task, error.message);
          errors.push([scene, task, error.message]);
        }
      }
    }
    await Promise.all([worker(), worker(), worker()]);
    console.log("Checked", count, "tasks");
    assert(count > 0);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
