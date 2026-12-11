// One current room, migrated old links, saved cameras and laundry controls.
import assert from "node:assert/strict";
import {mkdir, writeFile} from "node:fs/promises";
const {chromium} = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || "playwright");
const base = process.env.ROBOSCENARIO_TEST_URL;
assert(base);
const output = process.env.ROBOSCENARIO_TEST_OUTPUT;
if (output) await mkdir(output, {recursive:true});
const browser = await chromium.launch({headless:true, ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE} : {}), args:["--no-sandbox","--disable-dev-shm-usage"]});
let session;
try {
  const page = await browser.newPage({viewport:{width:1440,height:1000}}), errors = [], rooms = [];
  page.on("pageerror", error => errors.push(error.message));
  const before = await (await page.request.get(base + "/api/runs")).json();
  for (const [room, original, expanded] of [
    ["living-room",[4.8,4.6],[6.8,6.4]],
    ["bedroom",[4.8,4.6],[6.8,6.4]],
    ["laundry",[4.1,3.4],[6.1,5.4]],
  ]) {
    await page.goto(base + "/" + room);
    await page.waitForFunction(() => !document.querySelector("#start").disabled);
    assert.equal(await page.locator("#room-layout").count(), 0);
    assert.equal(await page.locator("#robot-assets").count(), 0);
    assert.equal(await page.locator("#room-dimensions").textContent(), expanded.join(" × ") + " m");
    await page.waitForFunction(() => document.querySelector("#frame").complete && document.querySelector("#frame").naturalWidth > 0);
    if (output) await page.screenshot({path:output + "/" + room + "-spacious.png",fullPage:true});
    await page.goto(base + "/" + room + "?layout=original&assets=authored");
    await page.waitForFunction(() => !document.querySelector("#start").disabled);
    assert.equal(new URL(page.url()).searchParams.get("layout"), null);
    await page.reload();
    await page.waitForFunction(() => !document.querySelector("#start").disabled);
    await page.waitForFunction(dims => document.querySelector("#room-dimensions").textContent === dims, expanded.join(" × ") + " m");
    assert.equal(new URL(page.url()).searchParams.get("assets"), null);
    await page.setViewportSize({width:320,height:740});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    const camera = await page.locator("#frame-wrap").boundingBox();
    assert(camera.height >= 140, room + " camera must remain usable on phones: " + camera.height);
    const assets = await page.locator(".asset-scroll").boundingBox();
    assert(assets.height >= 80, room + " asset list must remain usable on phones");
    await page.locator("#asset-list [data-asset]").first().click();
    await page.waitForFunction(() => !document.querySelector("#asset-detail").hidden && !document.querySelector("#studio").getAttribute("aria-busy").includes("true"));
    const focus = await page.locator("#asset-focus").boundingBox();
    assert(focus.y >= 0 && focus.y + focus.height <= 741, room + " selected asset controls must remain reachable");
    if (output) await page.screenshot({path:output + "/" + room + "-phone.png",fullPage:true});
    await page.locator("#clear-selection").click();
    await page.setViewportSize({width:1440,height:1000});
    rooms.push({room, archived_dimensions:original, current_dimensions:expanded, old_links_migrated:true, phone:true});
  }
  const description = await (await page.request.get(base + "/api/laundry?layout=rover")).json();
  assert(description.views.every(view => view.preview?.includes("layout=rover")));
  const opened = page.waitForResponse(r => r.status() === 201 && r.url().endsWith("/laundry/interaction"), {timeout:120000});
  await page.locator("#start").click();
  const initial = await (await opened).json();
  session = initial.session;
  assert.equal(initial.layout, "rover");
  assert.equal(initial.native_model_sha256, description.native_model_sha256);
  assert.equal(await page.locator("#room-layout").count(), 0);
  const command = async value => {
    const response = await page.request.post(base + "/api/laundry/interaction/" + session, {data:value,timeout:90000});
    assert.equal(response.status(), 200, await response.text());
    return response.json();
  };
  assert((await command({action:"open"})).door_open);
  const transferred = await command({action:"transfer"});
  assert(transferred.placed && transferred.clear_of_washer);
  assert((await command({action:"close"})).door_closed);
  await page.locator("#stop").click();
  session = null;
  await page.waitForFunction(() => !document.querySelector("#start").disabled);
  assert.deepEqual(await (await page.request.get(base + "/api/runs")).json(), before);
  assert.deepEqual(errors, []);
  const evidence = {passed:true,rooms,laundry_native_controls:true,matching_preview_model:true,phone_camera_min_height:140,recording:false,new_jobs:0,errors};
  if (output) await writeFile(output + "/evidence.json", JSON.stringify(evidence,null,2) + "\n");
  console.log(JSON.stringify(evidence));
} finally {
  if (session) await fetch(base + "/api/laundry/interaction/" + session + "/stop", {method:"POST"});
  await browser.close();
}
