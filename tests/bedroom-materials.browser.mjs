// Native bedroom materials through the real room UI. No jobs or recordings.
import assert from "node:assert/strict";
import {mkdir, writeFile} from "node:fs/promises";
const {chromium} = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || "playwright");
const base = process.env.ROBOSCENARIO_TEST_URL, output = process.env.ROBOSCENARIO_TEST_OUTPUT;
assert(base && output); await mkdir(output, {recursive:true});
const browser = await chromium.launch({headless:true, executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE, args:["--no-sandbox", "--disable-dev-shm-usage"]});
let session;
let page, latest;
try {
 page = await browser.newPage({viewport:{width:1440,height:1000}});const errors=[];
 page.setDefaultTimeout(180000);
 page.on("pageerror", error=>errors.push(error.message));
 const before = await (await page.request.get(base+"/api/runs")).json();
 const scene = await (await page.request.get(base+"/api/bedroom")).json();
 assert.equal(scene.scene_identity.profile.native_backend,"mujoco-4.1.0");
 assert.equal(scene.assets.length,18);
 assert.match(scene.asset_models["wardrobe-linen"].representation,/deformable/);
 assert.equal(scene.scene_identity.sha256,(await (await page.request.get(base+"/api/bedroom/scene")).json()).lock.scene_sha256);
 let polls=0;
 page.on("response", async response=>{
  if(response.ok() && response.url().includes("/api/bedroom/interaction") && !response.url().endsWith("/stop")) {
   const value=await response.json(); if(value.session) {
    if(!latest || value.simulation_time_s>=latest.simulation_time_s)latest=value;
    if(response.request().postDataJSON()?.action==="frame")polls++;
   }
  }
 });
 const ready=()=>page.waitForFunction(()=>document.querySelector("#studio").getAttribute("aria-busy")==="false",null,{timeout:200000});
 const until=async(predicate,label)=>{
  const deadline=Date.now()+240000;
  while(!predicate()){assert(Date.now()<deadline,label);await page.waitForTimeout(150);}
 };
 const action=async name=>{
  const response=page.waitForResponse(r=>r.url().endsWith("/interaction/"+session)&&r.request().postDataJSON()?.action===name,{timeout:200000});
  await page.locator("#asset-"+name).click();
  const received=await response;const value=await received.json();
  assert(received.ok(),JSON.stringify(value));latest=value;await ready();return value;
 };
 const select=async id=>{
  await page.locator("#zone-choices").selectOption("all");
  await page.locator("#fixture-group").evaluate(el=>el.open=true);
  await page.locator(`[data-asset="${id}"]`).click();await ready();
  assert.notEqual(await page.locator("#message").getAttribute("data-error"),"true");
 };
 await page.goto(base+"/bedroom");
 await page.waitForFunction(()=>!document.querySelector("#start").disabled);
 await page.locator("#start").click();await ready();session=latest.session;
 assert.deepEqual(latest.scene_identity,scene.scene_identity);
 assert(latest.assets.every(asset=>asset.supported));
 await select("wardrobe-linen");
 assert(await page.locator("#asset-pick").isHidden());
 await page.locator("#asset-open").click();await ready();
 await until(()=>!latest.fixture_motions.length,"Wardrobe did not finish through frame polling");
 assert(latest.fixture_states["wardrobe-left"]>.9);
 await page.locator("#asset-focus").click();await ready();assert(latest.pin);
 await action("pick");
 assert.equal(latest.held,"wardrobe-linen");
 assert(!latest.textiles["wardrobe-linen"].supported);
 assert(latest.textiles["wardrobe-linen"].vertical_extent_m>.1);
 assert(latest.manual_textile_force_n<=1.500001);
 const observed=polls;await until(()=>polls>observed+2,"Held linen did not keep simulating");
 await page.screenshot({path:output+"/native-linen-held.png",fullPage:true});
 await action("place");
 assert.equal(latest.held,null);assert(latest.textiles["wardrobe-linen"].supported);
 await select("desk-drawer");
 await page.locator("#asset-open").click();await ready();
 await until(()=>!latest.fixture_motions.length,"Desk drawer did not finish");
 assert(latest.fixture_states["desk-drawer"]>.9);
 await page.locator("#asset-close").click();await ready();
 await until(()=>!latest.fixture_motions.length,"Desk drawer did not close");
 assert(latest.fixture_states["desk-drawer"]<.04);
 await select("bedroom-phone");
 await action("pick");
 assert.equal(latest.held,"bedroom-phone");
 assert(latest.cable.connector_error_m<.0005 && latest.cable.maximum_edge_strain<.001);
 await page.screenshot({path:output+"/phone-native-cable.png",fullPage:true});
 await action("place");
 assert.equal(latest.held,null);assert(latest.assets.find(a=>a.id==="bedroom-phone").supported);
 await page.setViewportSize({width:320,height:740});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await page.screenshot({path:output+"/mobile.png",fullPage:true});
 await page.locator("#stop").click();await ready();session=null;
 assert.deepEqual(await (await page.request.get(base+"/api/runs")).json(),before);
 assert.deepEqual(errors,[]);
 const result={passed:true,scene_identity:scene.scene_identity,linen_native_lift_place:true,
  closed_storage_gate:true,incremental_wardrobe_and_drawer:true,native_phone_cable:true,
  held_state_polling:true,mobile_layout:true,recording:false,new_jobs:0};
 await writeFile(output+"/evidence.json",JSON.stringify(result,null,2)+"\n");console.log(JSON.stringify(result));
}catch(error){
 if(page){
  await page.screenshot({path:output+"/failure.png",fullPage:true});
  await writeFile(output+"/failure.json",JSON.stringify({passed:false,error:String(error),message:await page.locator("#message").textContent(),last_frame:{...latest,image:undefined},recording:false},null,2)+"\n");
 }
 throw error;
}finally{
 if(session)await fetch(base+"/api/bedroom/interaction/"+session+"/stop",{method:"POST"});
 await browser.close();
}
