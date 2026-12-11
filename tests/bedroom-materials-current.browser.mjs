// Standard published launcher and high-shelf placement regression. No recordings.
import assert from "node:assert/strict";
import {mkdir,writeFile} from "node:fs/promises";
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||"playwright");
const base=process.env.ROBOSCENARIO_TEST_URL, output=process.env.ROBOSCENARIO_TEST_OUTPUT;
assert(base&&output);await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:["--no-sandbox","--disable-dev-shm-usage"]});
let session,page,latest;
try{
 page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(200000);
 const errors=[];page.on("pageerror",error=>errors.push(error.message));
 const before=await(await page.request.get(base+"/api/runs")).json();
 const scene=await(await page.request.get(base+"/api/bedroom")).json();
 const ready=()=>page.waitForFunction(()=>document.querySelector("#studio").getAttribute("aria-busy")==="false",null,{timeout:200000});
 page.on("response",async response=>{
  if(response.ok()&&response.url().includes("/api/bedroom/interaction")&&!response.url().endsWith("/stop")){
   const value=await response.json();if(value.session&&(!latest||value.simulation_time_s>=latest.simulation_time_s))latest=value;
  }
 });
 await page.goto(base+"/bedroom");await page.waitForFunction(()=>!document.querySelector("#start").disabled);
 const started=page.waitForResponse(r=>r.status()===201&&r.url().endsWith("/interaction"),{timeout:200000});
 await page.locator("#start").click();latest=await(await started).json();session=latest.session;await ready();
 assert(latest.current&&!latest.candidate);assert.equal(latest.native_backend,"mujoco-4.1.0");
 assert.deepEqual(latest.scene_identity,scene.scene_identity);
 await page.locator("#zone-choices").selectOption("all");
 await page.locator('[data-asset="wardrobe-jumper"]').click();await ready();
 await page.locator("#asset-open").click();await ready();
 const deadline=Date.now()+240000;
 while(latest.fixture_motions.length){assert(Date.now()<deadline,"Wardrobe polling did not finish");await page.waitForTimeout(150);}
 assert(latest.fixture_states["wardrobe-left"]>.9);
 const act=async name=>{
  const response=page.waitForResponse(r=>r.url().endsWith("/interaction/"+session)&&r.request().postDataJSON()?.action===name,{timeout:200000});
  const start=Date.now();await page.locator("#asset-"+name).click();const reply=await response;
  const value=await reply.json();assert(reply.ok(),JSON.stringify(value));latest=value;await ready();return Date.now()-start;
 };
 await act("pick");assert.equal(latest.held,"wardrobe-jumper");
 await page.screenshot({path:output+"/high-shelf-item-held.png",fullPage:true});
 const placementMs=await act("place");assert.equal(latest.held,null);
 const jumper=latest.assets.find(a=>a.id==="wardrobe-jumper");assert(jumper.supported);
 await page.screenshot({path:output+"/high-shelf-item-placed.png",fullPage:true});
 await page.locator("#stop").click();await ready();session=null;
 assert.deepEqual(await(await page.request.get(base+"/api/runs")).json(),before);assert.deepEqual(errors,[]);
 const evidence={passed:true,scene_identity:scene.scene_identity,standard_current_launcher:true,high_shelf_native_placement:true,placement_ms:placementMs,current_state_metadata:true,recording:false,new_jobs:0};
 await writeFile(output+"/evidence.json",JSON.stringify(evidence,null,2)+"\n");console.log(JSON.stringify(evidence));
}catch(error){
 if(page){await page.screenshot({path:output+"/failure.png",fullPage:true});await writeFile(output+"/failure.json",JSON.stringify({passed:false,error:String(error),message:await page.locator("#message").textContent(),frame:{...latest,image:undefined}},null,2)+"\n");}
 throw error;
}finally{
 if(session)await fetch(base+"/api/bedroom/interaction/"+session+"/stop",{method:"POST"});await browser.close();
}
