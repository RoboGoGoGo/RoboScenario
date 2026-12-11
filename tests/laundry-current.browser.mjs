// Complete current-room UI path. Diagnostics/screenshots only; no jobs or recordings.
import assert from "node:assert/strict";
import {mkdir,writeFile} from "node:fs/promises";
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||"playwright");
const base=process.env.ROBOSCENARIO_TEST_URL, output=process.env.ROBOSCENARIO_TEST_OUTPUT;
assert(base&&output);
await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:["--no-sandbox","--disable-dev-shm-usage"]});
let session;
try {
 const page=await browser.newPage({viewport:{width:1440,height:1000}}), errors=[];
 page.on("pageerror",error=>errors.push(error.message));
 const before=await (await page.request.get(base+"/api/runs")).json();
 const scene=await (await page.request.get(base+"/api/laundry")).json();
 assert.equal(scene.native_backend,"mujoco-4.1.0");
 assert.equal(scene.assets.length,21);
 assert.equal(scene.fixtures.length,13);
 assert.match(scene.asset_models["drawer-top"].representation,/CAD assembly/);
 assert.match(scene.asset_models.towel_cream.representation,/deformable/);
 assert.equal(scene.scene_identity.sha256,(await (await page.request.get(base+"/api/laundry/scene")).json()).lock.scene_sha256);
 let latest, polls=0;
 page.on("response",async response=>{
  if(response.ok()&&response.url().includes("/api/laundry/interaction")&&!response.url().endsWith("/stop")){
   const value=await response.json();if(value.session){latest=value;if(response.request().postDataJSON()?.action==="frame")polls++;}
  }
 });
 const ready=()=>page.waitForFunction(()=>document.querySelector("#studio").getAttribute("aria-busy")==="false",null,{timeout:120000});
 const until=async(predicate,label)=>{
  const deadline=Date.now()+180000;
  while(!predicate()) {assert(Date.now()<deadline,label);await page.waitForTimeout(150);}
 };
 const select=async id=>{
  await page.locator("#zone-choices").selectOption("all");
  await page.locator("#fixture-group").evaluate(el=>el.open=true);
  await page.locator(`[data-asset="${id}"]`).click();await ready();
  assert.notEqual(await page.locator("#message").getAttribute("data-error"),"true");
 };
 await page.goto(base+"/laundry?layout=original");
 await page.waitForFunction(()=>!document.querySelector("#start").disabled);
 await page.locator("#start").click();await ready();
 session=latest.session;
 assert.deepEqual(latest.scene_identity,scene.scene_identity);
 assert(latest.assets.every(asset=>asset.supported));
 await select("washer");
 await page.locator("#asset-open").click();await ready();
 await until(()=>!latest.fixture_motions.length,"Washer opening did not finish through UI polling");
 assert(latest.door_deg>99);
 const open=latest.door_deg;
 await page.screenshot({path:output+"/washer-open.png",fullPage:true});
 await select("washer-drum");
 await page.locator("#asset-open").click();await ready();
 assert.equal(await page.locator("#message").getAttribute("data-error"),"true");
 assert.match(await page.locator("#message").textContent(),/Close the appliance door/);
 await select("washer");
 await page.locator("#asset-close").click();await ready();
 await until(()=>!latest.fixture_motions.length,"Washer close did not finish");
 assert(latest.door_closed);
 await select("washer-drum");
 await page.locator("#asset-open").click();await ready();
 await until(()=>latest.drums.washer.speed_rpm>10,"Live drum never accelerated");
 const spinning=latest.drums.washer.speed_rpm;
 await page.locator("#asset-close").click();await ready();
 assert(!latest.drums.washer.running&&Math.abs(latest.drums.washer.speed_rpm)<.25);
 const stoppedPolls=polls;
 await page.waitForTimeout(1200);
 assert.equal(polls,stoppedPolls,"Stopped simulation kept polling");
 await select("drawer-top");
 await page.locator("#asset-open").click();await ready();
 await until(()=>!latest.fixture_motions.length,"CAD drawer did not finish opening");
 assert(latest.drawer_travel_m.top>.39);
 await page.locator("#asset-close").click();await ready();
 await until(()=>!latest.fixture_motions.length,"CAD drawer did not finish closing");
 assert(Math.abs(latest.drawer_travel_m.top)<.01);
 await select("towel_cream");
 assert(latest.pin);
 await page.locator("#asset-pick").click();await ready();
 assert.equal(latest.held,"towel_cream");
 assert(latest.textiles.towel_cream.vertical_extent_m>.1);
 assert(latest.manual_textile_force_n<=1.500001);
 await page.screenshot({path:output+"/native-towel-held.png",fullPage:true});
 await page.locator("#asset-place").click();await ready();
 assert.equal(latest.held,null);assert(latest.textiles.towel_cream.supported);
 await select("stain_spray");
 await page.locator("#asset-pick").click();await ready();
 assert.equal(latest.held,"stain_spray");
 const height=latest.assets.find(asset=>asset.id==="stain_spray").position_m[2];
 const observed=polls;
 await until(()=>polls>observed+2,"Held rigid prop was not updated");
 assert(Math.abs(latest.assets.find(asset=>asset.id==="stain_spray").position_m[2]-height)<.03);
 await page.locator("#asset-place").click();await ready();
 assert.equal(latest.held,null);assert(latest.assets.find(asset=>asset.id==="stain_spray").supported);
 await page.setViewportSize({width:320,height:740});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await page.screenshot({path:output+"/phone.png",fullPage:true});
 await page.locator("#stop").click();await ready();session=null;
 assert.deepEqual(await (await page.request.get(base+"/api/runs")).json(),before);
 assert.deepEqual(errors,[]);
 const evidence={passed:true,scene_identity:scene.scene_identity,washer_open_deg:open,drum_speed_rpm:spinning,
                 door_interlock:true,native_towel_lift_place:true,rigid_hold_during_poll:true,cad_drawer:true,
                 single_current_room:true,phone:true,new_jobs:0,recording:false};
 await writeFile(output+"/evidence.json",JSON.stringify(evidence,null,2)+"\n");
 console.log(JSON.stringify(evidence));
}finally{
 if(session)await fetch(base+"/api/laundry/interaction/"+session+"/stop",{method:"POST"});
 await browser.close();
}
