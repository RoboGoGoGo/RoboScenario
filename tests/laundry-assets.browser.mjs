const { chromium } = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || "playwright");
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import {observePBRSource} from './pbr-source-evidence.mjs';
const out=process.env.ROBOSCENARIO_TEST_OUTPUT || "runs/laundry-assets-browser";
const base=process.env.ROBOSCENARIO_TEST_URL;
const expectPBR=process.env.ROBOSCENARIO_EXPECT_PBR==='1';
assert(base,"Set ROBOSCENARIO_TEST_URL to a disposable local RoboScenario app.");
await mkdir(out,{recursive:true});
const browser=await chromium.launch({
 ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE} : {}),
 args:["--no-sandbox","--disable-dev-shm-usage",...(expectPBR?['--enable-unsafe-swiftshader','--use-angle=swiftshader','--enable-webgl']:[])],headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}});
page.setDefaultTimeout(180000);
const loadedPBRSource=expectPBR?observePBRSource(page):null;
let latest;
page.on('response',async response=>{if(response.ok()&&response.url().includes('/api/laundry/interaction')&&!response.url().endsWith('/stop')){const value=await response.json();if(value.pbr_identity)latest=value;}});
const errors=[];page.on("pageerror",e=>errors.push(e.message));
const results=[];
async function ready(){
 await page.waitForFunction(()=>document.querySelector("#studio").getAttribute("aria-busy")==="false",null,{timeout:120000});
 assert.notEqual(await page.locator("#message").getAttribute("data-error"),"true",await page.locator("#message").textContent());
}
async function button(name){
 if(name==="Reset room")await page.getByRole("tab",{name:"Room controls",exact:true}).click();
 await page.getByRole("button",{name,exact:true}).click();await ready();
 if(name==="Reset room")await page.getByRole("tab",{name:"Assets",exact:true}).click();
}
async function select(id){
 await page.locator("#asset-search").fill("");
 await page.locator("#zone-choices").selectOption("all");
 if(await page.locator(`#fixture-list [data-asset="${id}"]`).count())await page.locator("#fixture-group").evaluate(el=>el.open=true);
 await page.locator(`[data-asset="${id}"]`).click();await ready();
}
try{
 const startupDeadline=Date.now()+120000;
 while(true){try{if((await page.request.get(base+'/api/app',{timeout:3000})).ok())break;}catch{}assert(Date.now()<startupDeadline,'The QA workspace did not become ready');await page.waitForTimeout(200);}
 await page.goto(base+"/laundry");
 const scene=await (await page.request.get(base+"/api/laundry")).json();
 await page.waitForFunction(()=>document.querySelector("#frame").complete && document.querySelector("#frame").naturalWidth>0);
 assert.equal(await page.locator("[data-asset]").count(),scene.assets.length+scene.fixtures.length);
 if(expectPBR)await page.waitForFunction(()=>window.workspacePBR?.ready&&workspacePBR.frame.pbr_preview,null,{timeout:240000});
 await page.screenshot({path:out+"/inventory.png",fullPage:true});
 assert.equal(await page.locator("#camera-choices [data-view]").count(),6);
 await select("detergent_sage");
 assert.equal(await page.locator("#start").isVisible(),true,"Browsing assets should use saved views without starting the simulator");
 await page.reload();await ready();
 assert.equal(await page.locator("#asset-name").textContent(),"Sage detergent jug","Asset selection survives a reload");
 for(const asset of scene.assets){
   if(results.length)await button("Reset room");
   await select(asset.id);
   assert.equal(await page.locator("#asset-name").textContent(),asset.name);
   if(asset.station==="storage"||asset.id==="practice_block"){
     await page.locator("#asset-open").click();await ready();
   }
   await button("Pick up");
   assert.match(await page.locator("#asset-status").textContent(),/Held/);
   assert.equal(await page.locator("#asset-pin").isVisible(),true);
   await button("Place");
   assert.match(await page.locator("#asset-status").textContent(),/Supported/);
   results.push({id:asset.id,picked:true,placed:true});
   console.log(JSON.stringify({stage:'asset',completed:results.length,total:scene.assets.length,id:asset.id}));
 }
 await button("Reset room");
 for(const id of ["drawer-top","drawer-middle","drawer-bottom","sink-door","storage","dryer","washer","sink"]){
   await select(id);
   await button(id==="sink"?"Turn lever":"Open");
   await button(id==="sink"?"Return lever":"Close");
   console.log(JSON.stringify({stage:'fixture',id,opened_and_closed:true}));
 }
 await select("detergent_sage");
 await button("Reset room"); // Preserve the close camera, clear native selection.
 const selection=page.waitForResponse(r=>r.url().includes("/api/laundry/interaction/") && r.request().postDataJSON()?.point);
 const rect=await page.locator("#frame").boundingBox();
 await page.locator("#frame").click({position:{x:rect.width/2,y:rect.height/2}});await ready();
 assert.equal((await (await selection).json()).selected,"detergent_sage");
 await page.screenshot({path:out+"/asset-inspection.png",fullPage:true});
 await page.setViewportSize({width:390,height:844});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 assert(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight+1),"The phone workspace should fit the screen");
 assert.equal(await page.locator("#asset-detail").isVisible(),true);
 assert.equal(await page.locator("#message").isVisible(),true);
 await page.getByRole("tab",{name:"Assets",exact:true}).press("ArrowRight");
 assert.equal(await page.locator("#room-controls").isVisible(),true);
 await page.getByRole("tab",{name:"Room controls",exact:true}).press("ArrowLeft");
 await page.screenshot({path:out+"/mobile.png",fullPage:true});
 await page.getByRole("button",{name:"End live view",exact:true}).click();
 await page.waitForFunction(()=>!document.querySelector("#start").hidden);
 assert.deepEqual(errors,[]);
 await writeFile(out+"/result.json",JSON.stringify({passed:true,scene_sha256:scene.scene_identity.sha256,native_model_sha256:latest?.pbr_identity?.native_model_sha256,pbr_identity:latest?.pbr_identity,renderer_source_sha256:loadedPBRSource?await loadedPBRSource():null,assets:results,fixtures:8,coupled_pbr:expectPBR,recording:false,generated_episodes:0,errors},null,2));
 console.log("All asset pickup/place controls, fixture controls and mobile layout passed.");
}finally{
 await page.getByRole("button",{name:"End live view",exact:true}).click({timeout:1000}).catch(()=>{});
 await browser.close();
}
