// CAD mechanisms in the live bedroom. Screenshots and diagnostics only.
import assert from "node:assert/strict";
import {mkdir, writeFile} from "node:fs/promises";
const {chromium} = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || "playwright");
const base = process.env.ROBOSCENARIO_TEST_URL;
const output = process.env.ROBOSCENARIO_TEST_OUTPUT;
assert(base && output);
await mkdir(output, {recursive:true});
const browser = await chromium.launch({headless:true, executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE, args:["--no-sandbox", "--disable-dev-shm-usage"]});
let session;
try {
 const page = await browser.newPage({viewport:{width:1440,height:1000}});
 const errors = [], fixtures = [];
 page.on("pageerror", error=>errors.push(error.message));
 const before = await (await page.request.get(base + "/api/runs")).json();
 const query = "?layout=rover-cad-dresser";
 const description = await (await page.request.get(base + "/api/bedroom" + query)).json();
 assert.equal(description.scene_identity.profile.layout, "rover-cad-dresser");
 assert(description.scene_identity.profile.cad_assets.includes("cad-wardrobe"));
 assert.deepEqual(description.robot_trials, []);
 const pack = await (await page.request.get(base + "/api/bedroom/scene" + query)).json();
 assert.equal(pack.lock.scene_sha256, description.scene_identity.sha256);
 await page.goto(base + "/bedroom" + query);
 await page.waitForFunction(()=>!document.querySelector("#start").disabled);
 assert.equal(await page.locator("#room-layout").count(), 0);
 const opened = page.waitForResponse(r=>r.status()===201 && r.url().endsWith("/interaction"), {timeout:120000});
 await page.locator("#start").click();
 const initial = await (await opened).json(); session = initial.session;
 assert.deepEqual(initial.scene_identity, description.scene_identity);
 const ready = ()=>page.waitForFunction(()=>document.querySelector("#studio").getAttribute("aria-busy")==="false", {timeout:120000});
 await ready();
 await page.locator("#fixture-group").evaluate(el=>el.open=true);
 await page.locator("#zone-choices").selectOption("all");
 for (const suffix of ["top", "middle", "bottom"]) {
  const id = "dresser-" + suffix;
  await page.locator('[data-asset="' + id + '"]').click(); await ready();
  assert.match(await page.locator("#asset-model").textContent(), /CAD assembly/);
  const move = async open=>{
   const reply = page.waitForResponse(r=>r.status()===200 && r.url().endsWith("/interaction/" + session) && r.request().postDataJSON()?.fixture===id && r.request().postDataJSON()?.open===open, {timeout:120000});
   await page.locator(open ? "#asset-open" : "#asset-close").click();
   const frame = await (await reply).json(); await ready(); return frame;
  };
  const frame = await move(true);
  assert(frame.fixture_states[id]>.90);
  if (suffix==="top") assert(frame.assets.find(p=>p.id==="drawer-notebook").supported);
  await page.screenshot({path:output + "/" + suffix + ".png", fullPage:true});
  const closed = await move(false); assert(closed.fixture_states[id]<.04);
  fixtures.push({id, open:frame.fixture_states[id], closed:closed.fixture_states[id]});
 }
 for (const id of ["wardrobe-left", "wardrobe-right"]) {
  await page.locator('[data-asset="' + id + '"]').click(); await ready();
  assert.match(await page.locator("#asset-model").textContent(), /CAD assembly/);
  const move = async open=>{
   const reply = page.waitForResponse(r=>r.status()===200 && r.url().endsWith("/interaction/" + session) && r.request().postDataJSON()?.fixture===id && r.request().postDataJSON()?.open===open, {timeout:120000});
   await page.locator(open ? "#asset-open" : "#asset-close").click();
   const frame = await (await reply).json(); await ready(); return frame;
  };
  const open = await move(true); assert(open.fixture_states[id]>.90);
  await page.screenshot({path:output + "/" + id + ".png", fullPage:true});
  const closed = await move(false); assert(closed.fixture_states[id]<.04);
  fixtures.push({id,open:open.fixture_states[id],closed:closed.fixture_states[id]});
 }
 for (const id of ["nightstand-left-bottom","nightstand-left-top","nightstand-right-bottom","nightstand-right-top","desk-drawer","bed-drawer-left","bed-drawer-right"]) {
  await page.locator('[data-asset="' + id + '"]').click(); await ready();
  assert.match(await page.locator("#asset-model").textContent(), /CAD assembly/);
  const move = async open=>{
   const reply = page.waitForResponse(r=>r.status()===200 && r.url().endsWith("/interaction/" + session) && r.request().postDataJSON()?.fixture===id && r.request().postDataJSON()?.open===open, {timeout:120000});
   await page.locator(open ? "#asset-open" : "#asset-close").click();
   const frame = await (await reply).json(); await ready(); return frame;
  };
  const open = await move(true); assert(open.fixture_states[id]>.90);
  await page.screenshot({path:output + "/" + id + ".png",fullPage:true});
  const closed = await move(false); assert(closed.fixture_states[id]<.04);
  fixtures.push({id,open:open.fixture_states[id],closed:closed.fixture_states[id]});
 }
 const retrieval = [];
 for (const id of ["wardrobe-linen", "wardrobe-jumper"]) {
  await page.locator('[data-asset="' + id + '"]').click(); await ready();
  if (id==="wardrobe-linen") {
   assert(await page.locator("#asset-pick").isHidden());
   await page.locator("#asset-open").click(); await ready();
  }
  const picked = page.waitForResponse(async r=>r.status()===200 && r.url().endsWith("/interaction/" + session) && (await r.json()).held===id, {timeout:120000});
  await page.locator("#asset-pick").click(); await picked; await ready();
  const placed = page.waitForResponse(r=>r.status()===200 && r.url().endsWith("/interaction/" + session) && r.request().postDataJSON()?.action==="place", {timeout:120000});
  await page.locator("#asset-place").click();
  const frame = await (await placed).json(); await ready();
  assert.equal(frame.held,null); assert(frame.assets.find(p=>p.id===id).supported);
  retrieval.push({id,picked:true,placed_supported:true});
 }
 await page.setViewportSize({width:320,height:740});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await page.screenshot({path:output + "/phone.png", fullPage:true});
 await page.locator("#stop").click(); session=null;
 await page.waitForFunction(()=>!document.querySelector("#start").disabled);
 const legacy = await (await page.request.get(base + "/api/bedroom?layout=rover")).json();
 assert.equal(legacy.scene_identity.sha256, description.scene_identity.sha256);
 assert.deepEqual(await (await page.request.get(base + "/api/runs")).json(), before);
 assert.deepEqual(errors, []);
 const evidence = {passed:true, scene_identity:description.scene_identity, fixtures, retrieval, phone:true, single_current_room:true, recording:false, new_jobs:0};
 await writeFile(output + "/evidence.json", JSON.stringify(evidence,null,2) + "\n");
 console.log(JSON.stringify(evidence));
} finally {
 if (session) await fetch(base + "/api/bedroom/interaction/" + session + "/stop", {method:"POST"});
 await browser.close();
}
